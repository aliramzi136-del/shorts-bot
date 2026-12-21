"""المنسّق الرئيسي.
كل تشغيل بيكمّل الناقص ليوم بكرة (UTC) لحد ما يوصل لـ 5 فيديوهات مجدولة.
الـ workflow بيشتغل أكتر من مرة في اليوم، فلو فشل مرة التشغيل اللي بعده بيكمّل."""
import argparse, os, random, re, shutil, sys, tempfile, time, datetime as dt
import config, state, sources, ideas, scriptgen, factcheck, tashkeel, topicfilter, learning, voice, footage, render

def utcnow():
    return dt.datetime.now(dt.timezone.utc)

def target_day():
    """الجدولة دايمًا لليوم اللي بعده، مش نفس اليوم."""
    return (utcnow() + dt.timedelta(days=1)).date()

def scheduled_for(st, day):
    return [p for p in st.get("published", []) if str(p.get("publish_at", "")).startswith(day.isoformat())]

def slot_times(day, first_index, n):
    out = []
    for i in range(first_index, first_index + n):
        h, m = map(int, config.SLOTS_UTC[i % len(config.SLOTS_UTC)].split(":"))
        t = dt.datetime(day.year, day.month, day.day, h, m, tzinfo=dt.timezone.utc)
        out.append(t + dt.timedelta(minutes=random.randint(-config.SLOT_JITTER_MIN, config.SLOT_JITTER_MIN)))
    return out

def hook_text(script):
    t = script["scenes"][0]["text"].strip()
    first = re.split(r"[.!؟?،,:]", t)[0].strip() or t
    if config.LANG_CODE != "ar":
        first = first.upper()
    words = first.split()
    if len(words) > 12:   # جملة طويلة: بنقصها عند كلمة ونحط ... بدل ما تتقطع في نص الكلام
        words = words[:10]
        words[-1] += "..."
    return r"\N".join(" ".join(words[i:i + 3]) for i in range(0, len(words), 3))

def make_video(script, workdir, used_clips=None):
    voice_name = random.choice(config.VOICES)
    texts = [s.get("tts") or s["text"] for s in script["scenes"]]
    audio, durs, scene_words = voice.synth_script(texts, voice_name, workdir)   # صوت واحد متصل
    used_clips = used_clips if used_clips is not None else set()
    parts = []
    cat_q = config.CATEGORY_FOOTAGE.get(script.get("category", "other"), config.CATEGORY_FOOTAGE["other"])
    for i, sc in enumerate(script["scenes"]):
        # مشهد طويل بيتقسم لأكتر من لقطة، عشان ما تفضلش نفس الصورة 9 ثواني
        n_parts = 1 if durs[i] <= 5.0 else (2 if durs[i] <= 9.0 else 3)
        sub = durs[i] / n_parts
        q, alt, topic = sc.get("query"), sc.get("alt"), script.get("topic_query")
        orders = [[q, alt, topic], [alt, q, topic], [topic, alt, q]]
        for j in range(n_parts):
            queries = orders[j] + [random.choice(cat_q)]
            kind, path = footage.find_visual(queries, used_clips, os.path.join(workdir, f"c{i}_{j}"))
            part = os.path.join(workdir, f"s{i}_{j}.mp4")
            if kind == "image":
                render.render_image(path, sub, part)
            else:
                render.render_clip(path, sub, part)   # path=None => خلفية سادة كحل أخير
            parts.append(part)
    total = sum(durs)
    if total > config.MAX_VIDEO_SECONDS + 2:
        print(f"[!] الفيديو {total:.0f}ث - أطول من المتوقع")
    ass = os.path.join(workdir, "subs.ass")
    voice.build_ass([(0.0, words) for words in scene_words], ass, hook=hook_text(script))
    joined = os.path.join(workdir, "joined.mp4")
    render.concat(parts, joined, workdir)
    music = os.path.join(workdir, "music.m4a")
    try:
        render.make_music(music, total + 1)
    except Exception as e:
        print(f"[i] الموسيقى فشلت ({e}) - هكمل من غيرها")
        music = None
    final = os.path.join(workdir, "final.mp4")
    render.finalize(joined, ass, audio, final, music=music)
    return final

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=config.VIDEOS_PER_DAY, help="العدد المطلوب ليوم بكرة")
    ap.add_argument("--no-upload", action="store_true", help="اعمل الفيديو بس (للتجربة)")
    ap.add_argument("--out", default="output")
    args = ap.parse_args()

    st = state.load()
    st.setdefault("published", [])
    st.setdefault("fails", {})
    learning.refresh_stats(st)
    state.save(st)

    day = target_day()
    existing = len(scheduled_for(st, day))
    full = args.no_upload or learning.confirmed_public(st) is True
    target = args.count if full else min(args.count, config.CANARY_PER_DAY)
    if not full:
        print(f"🐤 وضع الاختبار: {target} فيديو في اليوم لحد ما أول فيديو يتنشر علنًا (الـ Audit غالبًا لسه ما اتوافقش).")
    need = target if args.no_upload else target - existing
    if need <= 0:
        print(f"✅ يوم {day} مكتمل ({existing} فيديو مجدول). مفيش حاجة تتعمل.")
        return 0
    print(f"الهدف: {target} فيديو ليوم {day} | موجود {existing} | ناقص {need}")
    slots = slot_times(day, existing, need)

    candidates = sources.find_candidates(st["used_source_ids"])
    candidates = [c for c in candidates if st["fails"].get(c["id"], 0) < 2]
    print(f"لقيت {len(candidates)} فكرة مرشحة")
    recent = [p.get("title", "") for p in st["published"][-40:]]
    hint = learning.hints(st)
    if recent:   # عشان المواضيع ما تتكررش
        hint = (hint + " " if hint else "") + "Avoid topics too similar to these recent videos: " + " | ".join(recent[-25:]) + "."
    print("[i] تلميحات التعلم:", (hint[:300] + "...") if len(hint) > 300 else (hint or "(لسه مفيش بيانات كفاية)"))
    candidates = topicfilter.filter_candidates(candidates, hints=hint)
    if len(candidates) < need * 3:   # الأفكار قربت تخلص: نكمّل بأفكار ثابتة من Gemini
        extra = ideas.generate(need * 4, recent)
        extra = [e for e in extra if e["id"] not in st["used_source_ids"]]
        print(f"[i] أفكار المصادر قليلة ({len(candidates)}) - ضفت {len(extra)} فكرة احتياطية")
        candidates += extra

    done = fails = 0
    deadline = time.time() + config.MAX_RUN_MINUTES * 60
    for idea in candidates:
        if done >= need or fails >= 3:
            break
        if time.time() > deadline:
            print("⏱️ خلّصت المدة المسموحة للتشغيل ده - التشغيل الجاي هيكمّل.")
            break
        print(f"\n== [{done + 1}/{need}] {idea['title']} ({idea['channel']}, x{idea['score']:.1f})")
        workdir = tempfile.mkdtemp(prefix="short_")
        try:
            transcript = "" if idea["id"].startswith("gen:") else sources.get_transcript(idea["id"])
            script = scriptgen.generate(idea, transcript)
            script = factcheck.review(script, idea)
            if script is None:
                print("   [x] الفكرة اترفضت من مراجع الحقائق - بنجرب غيرها")
                st["used_source_ids"].append(idea["id"])
                state.save(st)
                continue
            print("   العنوان:", script["title"])
            script = tashkeel.prepare(script)
            used_before = set(st.get("used_visuals", []))
            used_now = set(used_before)
            final = make_video(script, workdir, used_clips=used_now)
            st["used_visuals"] = (st.get("used_visuals", []) + sorted(used_now - used_before))[-200:]
            if args.no_upload:
                os.makedirs(args.out, exist_ok=True)
                dest = os.path.join(args.out, f"{done + 1}.mp4")
                shutil.copy(final, dest)
                print("   اتحفظ:", dest)
            else:
                import uploader
                when = slots[done].strftime("%Y-%m-%dT%H:%M:%SZ")
                vid = uploader.upload(final, script, when)
                st["published"].append({"video_id": vid, "title": script["title"], "source": idea["id"],
                                        "source_channel": idea["channel"],
                                        "category": script.get("category", "other"), "publish_at": when})
                print(f"   اترفع {vid} وهيتنشر {when}")
            st["used_source_ids"].append(idea["id"])
            state.save(st)
            done += 1
            fails = 0
        except Exception as e:
            fails += 1
            st["fails"][idea["id"]] = st["fails"].get(idea["id"], 0) + 1
            state.save(st)
            print(f"[!] فشلت الفكرة دي: {type(e).__name__}: {str(e)[:300]}")
        finally:
            shutil.rmtree(workdir, ignore_errors=True)
        time.sleep(7)

    print(f"\nخلصنا: {done}/{need}")
    if done < need:
        print("⚠️ العدد ناقص. التشغيل الجاي في الـ workflow هيكمّل الباقي تلقائيًا.")
        if args.no_upload:
            return 0 if done >= 1 else 1
        # إيميل الفشل بيتبعت بس لو ده آخر تشغيل في اليوم واليوم لسه ناقص
        return 1 if utcnow().hour >= 7 else 0
    return 0

if __name__ == "__main__":
    sys.exit(main())
