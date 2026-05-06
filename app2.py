# -*- coding: utf-8 -*-
from flask import Flask, render_template, request, jsonify
from werkzeug.utils import secure_filename
from groq import Groq
import PyPDF2
import os, json, re, base64, datetime, random

app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = 'uploads'
os.makedirs('uploads', exist_ok=True)

client = Groq(api_key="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")

syllabus_storage = {"text": "", "subjects": {}}
interview_sessions = {}

def extract_text(file):
    filename = secure_filename(file.filename)
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    file.save(filepath)
    if filename.lower().endswith('.pdf'):
        text = ""
        with open(filepath, 'rb') as f:
            reader = PyPDF2.PdfReader(f)
            for page in reader.pages:
                text += page.extract_text() or ""
        return text
    elif filename.lower().endswith(('.png','.jpg','.jpeg')):
        with open(filepath, 'rb') as f:
            img_data = base64.b64encode(f.read()).decode('utf-8')
        ext = filename.rsplit('.',1)[-1].lower()
        mime = 'image/jpeg' if ext in ['jpg','jpeg'] else 'image/png'
        return f"IMAGE:{mime}:{img_data}"
    else:
        with open(filepath, 'r', encoding='utf-8') as f:
            return f.read()

@app.route('/', methods=['GET', 'POST'])
def home():
    result = None; cheatsheet = None; error = None
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'calculate':
            subject = request.form['subject']
            total_marks = int(request.form['marks'])
            total_chapters = int(request.form['chapters'])
            result = {"subject": subject, "pass_marks": total_marks * 0.35, "important": int(total_chapters / 2)}
        elif action == 'cheatsheet':
            if 'syllabus' not in request.files or not request.files['syllabus'].filename:
                error = "No file selected!"
            else:
                try:
                    uploaded_file = request.files['syllabus']
                    subject_name = request.form.get('subject_name', 'Default')
                    syllabus_text = extract_text(uploaded_file)
                    if syllabus_text.startswith("IMAGE:"):
                        prompt = ("Analyze this handwritten notes image and create:\n"
                                 "SECTION 1: TOP 10 IMPORTANT TOPICS\n"
                                 "SECTION 2: 10 MCQ QUESTIONS\n"
                                 "SECTION 3: QUICK CHEAT SHEET")
                    else:
                        syllabus_storage["text"] = syllabus_text
                        syllabus_storage["subjects"][subject_name] = syllabus_text
                        prompt = ("You are an expert exam teacher. Read this syllabus and give:\n\n"
                                 "SECTION 1: TOP 10 IMPORTANT TOPICS\nFor each: Name, Explanation, Why important\n\n"
                                 "SECTION 2: 10 MCQ QUESTIONS\nQ1. [Question]\nA) B) C) D)\nANSWER: WHY:\n\n"
                                 "SECTION 3: QUICK CHEAT SHEET\n- 10 most important points\n\n"
                                 "Syllabus:\n" + syllabus_text)
                    response = client.chat.completions.create(
                        model="llama-3.3-70b-versatile",
                        messages=[{"role": "user", "content": prompt}],
                        max_tokens=3000)
                    cheatsheet = response.choices[0].message.content
                except Exception as e:
                    error = "Error: " + str(e)
    return render_template('neha.html', result=result, cheatsheet=cheatsheet, error=error,
                           subjects=list(syllabus_storage["subjects"].keys()))

@app.route('/switch_subject', methods=['POST'])
def switch_subject():
    subject = request.json.get('subject', '')
    if subject in syllabus_storage["subjects"]:
        syllabus_storage["text"] = syllabus_storage["subjects"][subject]
        return jsonify({"success": True, "message": f"{subject} loaded!"})
    return jsonify({"success": False, "message": "Subject not found!"})

@app.route('/chat', methods=['POST'])
def chat():
    user_msg = request.json.get('message', '')
    lang = request.json.get('lang', 'en')
    syllabus_text = syllabus_storage.get("text", "")
    if not syllabus_text:
        return jsonify({"reply": "Please generate a cheat sheet first!"})
    try:
        lang_note = "Reply in Gujarati." if lang=='gu' else "Reply in Hindi." if lang=='hi' else "Reply in English."
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[
                {"role": "system", "content": f"{lang_note} You are a helpful exam teacher. Answer based on: {syllabus_text[:2000]} Keep answers short."},
                {"role": "user", "content": user_msg}
            ], max_tokens=500)
        return jsonify({"reply": response.choices[0].message.content})
    except Exception as e:
        return jsonify({"reply": "Error: " + str(e)})

@app.route('/generate_quiz', methods=['POST'])
def generate_quiz():
    syllabus_text = syllabus_storage.get("text", "")
    if not syllabus_text:
        return jsonify({"error": "Generate Cheat Sheet first!"})
    try:
        prompt = ("Create exactly 8 exam questions. 5 MCQ (1 mark) + 3 written (5 marks).\n"
                 "Return ONLY valid JSON:\n"
                 '[{"type":"mcq","question":"...","options":["A","B","C","D"],"answer":"exact text","explanation":"...","marks":1},'
                 '{"type":"written","question":"...","answer":"...","explanation":"...","marks":5}]\n\n'
                 "Syllabus:\n" + syllabus_text[:3000])
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}], max_tokens=2000)
        text = response.choices[0].message.content
        match = re.search(r'\[.*\]', text, re.DOTALL)
        if match:
            return jsonify({"questions": json.loads(match.group())})
        return jsonify({"error": "Quiz generate failed!"})
    except Exception as e:
        return jsonify({"error": str(e)})

@app.route('/generate_flashcards', methods=['POST'])
def generate_flashcards():
    syllabus_text = syllabus_storage.get("text", "")
    if not syllabus_text:
        return jsonify({"error": "Generate Cheat Sheet first!"})
    try:
        prompt = ("Create 10 flashcards. Return ONLY JSON:\n"
                 '[{"front":"Question","back":"Answer"}]\n\nSyllabus:\n' + syllabus_text[:3000])
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}], max_tokens=1500)
        text = response.choices[0].message.content
        match = re.search(r'\[.*\]', text, re.DOTALL)
        if match:
            return jsonify({"cards": json.loads(match.group())})
        return jsonify({"error": "Failed!"})
    except Exception as e:
        return jsonify({"error": str(e)})

@app.route('/generate_plan', methods=['POST'])
def generate_plan():
    data = request.json
    syllabus_text = syllabus_storage.get("text", "")
    if not syllabus_text:
        return jsonify({"error": "Generate Cheat Sheet first!"})
    try:
        prompt = (f"Study plan. Exam: {data.get('exam_date')}. Hours/day: {data.get('hours',3)}.\n"
                 "Return ONLY JSON:\n"
                 '[{"day":"Day 1","date":"2024-01-01","topics":["Topic"],"hours":3,"tip":"tip"}]\n\n'
                 "Syllabus:\n" + syllabus_text[:2000])
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}], max_tokens=2000)
        text = response.choices[0].message.content
        match = re.search(r'\[.*\]', text, re.DOTALL)
        if match:
            return jsonify({"plan": json.loads(match.group())})
        return jsonify({"error": "Failed!"})
    except Exception as e:
        return jsonify({"error": str(e)})

@app.route('/save_score', methods=['POST'])
def save_score():
    data = request.json
    scores = json.loads(open('scores.json').read()) if os.path.exists('scores.json') else []
    scores.append(data)
    scores = sorted(scores, key=lambda x: x.get('pct', 0), reverse=True)[:20]
    open('scores.json', 'w').write(json.dumps(scores))
    return jsonify({"success": True})

@app.route('/get_leaderboard')
def get_leaderboard():
    if os.path.exists('scores.json'):
        return jsonify({"scores": json.loads(open('scores.json').read())})
    return jsonify({"scores": []})

@app.route('/solve_doubt', methods=['POST'])
def solve_doubt():
    doubt = request.json.get('doubt', '')
    lang = request.json.get('lang', 'en')
    syllabus_text = syllabus_storage.get("text", "")
    try:
        lang_note = "Reply in Gujarati." if lang=='gu' else "Reply in Hindi." if lang=='hi' else "Reply in English."
        prompt = (f"{lang_note} Solve this doubt with simple explanation + real example + memory trick.\n"
                 f"Context: {syllabus_text[:500]}\nDoubt: {doubt}")
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}], max_tokens=800)
        return jsonify({"answer": response.choices[0].message.content})
    except Exception as e:
        return jsonify({"answer": "Error: " + str(e)})

@app.route('/prev_year_questions', methods=['POST'])
def prev_year_questions():
    subject = request.json.get('subject', '')
    syllabus_text = syllabus_storage.get("text", subject)
    try:
        prompt = (f"Generate 10 previous year exam questions for: {subject}\n"
                 f"Context: {syllabus_text[:1500]}\n"
                 "Return ONLY JSON:\n"
                 '[{"year":"2023","question":"...","type":"MCQ","marks":2,"answer":"..."}]')
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}], max_tokens=2000)
        text = response.choices[0].message.content
        match = re.search(r'\[.*\]', text, re.DOTALL)
        if match:
            return jsonify({"questions": json.loads(match.group())})
        return jsonify({"error": "Failed!"})
    except Exception as e:
        return jsonify({"error": str(e)})

@app.route('/generate_mindmap', methods=['POST'])
def generate_mindmap():
    topic = request.json.get('topic', '')
    syllabus_text = syllabus_storage.get("text", "")
    try:
        prompt = (f"Mind map for: {topic}\nContext: {syllabus_text[:1000]}\n"
                 "Return ONLY JSON:\n"
                 '{"center":"Topic","branches":[{"name":"Branch","color":"#ff6400","sub":["Sub1","Sub2"]}]}')
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}], max_tokens=1000)
        text = response.choices[0].message.content
        match = re.search(r'\{.*\}', text, re.DOTALL)
        if match:
            return jsonify({"mindmap": json.loads(match.group())})
        return jsonify({"error": "Failed!"})
    except Exception as e:
        return jsonify({"error": str(e)})

@app.route('/mock_interview', methods=['POST'])
def mock_interview():
    data = request.json
    action = data.get('action', 'start')
    subject = data.get('subject', 'General')
    sid = data.get('session_id', 'default')
    lang = data.get('lang', 'en')
    syllabus_text = syllabus_storage.get("text", "")
    lang_note = "Reply in Gujarati." if lang=='gu' else "Reply in Hindi." if lang=='hi' else "Reply in English."
    if action == 'start':
        interview_sessions[sid] = []
        try:
            prompt = (f"{lang_note} You are an interviewer for {subject}. "
                     f"Context: {syllabus_text[:800]}\nAsk the first simple interview question.")
            response = client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=[{"role": "user", "content": prompt}], max_tokens=200)
            q = response.choices[0].message.content
            interview_sessions[sid].append({"role": "assistant", "content": q})
            return jsonify({"question": q})
        except Exception as e:
            return jsonify({"error": str(e)})
    elif action == 'answer':
        answer = data.get('answer', '')
        if sid not in interview_sessions:
            interview_sessions[sid] = []
        interview_sessions[sid].append({"role": "user", "content": answer})
        try:
            sys_msg = (f"{lang_note} You are an expert interviewer for {subject}. "
                      f"Syllabus: {syllabus_text[:600]}\n"
                      "Give brief feedback then ask next question. "
                      "Format: FEEDBACK: [feedback] | NEXT: [question]")
            msgs = [{"role": "system", "content": sys_msg}] + interview_sessions[sid][-6:]
            response = client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=msgs, max_tokens=350)
            reply = response.choices[0].message.content
            interview_sessions[sid].append({"role": "assistant", "content": reply})
            parts = reply.split('|') if '|' in reply else [reply, ""]
            fb = parts[0].replace('FEEDBACK:', '').strip()
            nq = parts[1].replace('NEXT:', '').replace('NEXT QUESTION:', '').strip() if len(parts)>1 else ""
            return jsonify({"feedback": fb, "next_question": nq})
        except Exception as e:
            return jsonify({"error": str(e)})

@app.route('/ocr_scan', methods=['POST'])
def ocr_scan():
    if 'image' not in request.files:
        return jsonify({"error": "No image!"})
    try:
        file = request.files['image']
        filename = secure_filename(file.filename)
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)
        with open(filepath, 'rb') as f:
            img_data = base64.b64encode(f.read()).decode('utf-8')
        prompt = ("Extract ALL text from this handwritten image carefully. "
                 "Organize it into:\n1. Main Topics\n2. Key Points\n3. Formulas/Definitions\n"
                 "Be accurate and detailed.")
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}], max_tokens=1500)
        return jsonify({"text": response.choices[0].message.content})
    except Exception as e:
        return jsonify({"error": str(e)})

@app.route('/ai_goals', methods=['POST'])
def ai_goals():
    data = request.json
    goal_text = data.get('goal', '')
    days = data.get('days', 30)
    try:
        prompt = (f"Create a {days}-day actionable plan for: {goal_text}\n"
                 "Return ONLY JSON:\n"
                 '{"milestones":[{"week":1,"target":"...","tasks":["task1","task2"],"tips":"tip"}],'
                 '"daily_habits":["habit1","habit2"],"success_tips":["tip1"]}')
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}], max_tokens=1500)
        text = response.choices[0].message.content
        match = re.search(r'\{.*\}', text, re.DOTALL)
        if match:
            return jsonify({"plan": json.loads(match.group())})
        return jsonify({"error": "Failed!"})
    except Exception as e:
        return jsonify({"error": str(e)})

@app.route('/group_notes', methods=['POST', 'GET'])
def group_notes():
    gf = 'group_notes.json'
    if request.method == 'POST':
        data = request.json
        notes = json.loads(open(gf).read()) if os.path.exists(gf) else []
        notes.insert(0, {
            "name": data.get('name', 'Anonymous'),
            "note": data.get('note', ''),
            "time": datetime.datetime.now().strftime("%d/%m %H:%M"),
            "subject": data.get('subject', 'General')
        })
        notes = notes[:50]
        open(gf, 'w').write(json.dumps(notes))
        return jsonify({"success": True})
    else:
        if os.path.exists(gf):
            return jsonify({"notes": json.loads(open(gf).read())})
        return jsonify({"notes": []})

# ============================================================
# NEW ROUTES — Word of Day, Explain, Summarize, Mnemonic,
#              Exam Predictor, Formula Finder, Daily Challenge
# ============================================================

@app.route('/word_of_day', methods=['POST'])
def word_of_day():
    data = request.json
    word = data.get('word', '')
    lang = data.get('lang', 'en')
    try:
        lang_note = "Reply in Gujarati." if lang=='gu' else "Reply in Hindi." if lang=='hi' else "Reply in English."
        if word:
            prompt = (f"{lang_note} Give detailed info about the word: '{word}'\n"
                     "Return ONLY JSON (no markdown):\n"
                     '{"word":"...","type":"noun/verb/adj","pronunciation":"/.../ ","meaning":"...","example":"...","synonyms":"word1, word2","antonyms":"word1, word2","memory_trick":"...","origin":"..."}')
        else:
            prompt = (f"{lang_note} Give a random interesting English vocabulary word useful for students.\n"
                     "Return ONLY JSON (no markdown):\n"
                     '{"word":"...","type":"noun/verb/adj","pronunciation":"/.../ ","meaning":"...","example":"...","synonyms":"word1, word2","antonyms":"word1, word2","memory_trick":"...","origin":"..."}')
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}], max_tokens=600)
        text = response.choices[0].message.content
        match = re.search(r'\{.*\}', text, re.DOTALL)
        if match:
            return jsonify({"word_data": json.loads(match.group())})
        return jsonify({"error": "Failed to get word!"})
    except Exception as e:
        return jsonify({"error": str(e)})

@app.route('/explain_concept', methods=['POST'])
def explain_concept():
    data = request.json
    topic = data.get('topic', '')
    level = data.get('level', 'medium')
    lang = data.get('lang', 'en')
    syllabus_text = syllabus_storage.get("text", "")
    try:
        lang_note = "Reply in Gujarati." if lang=='gu' else "Reply in Hindi." if lang=='hi' else "Reply in English."
        level_map = {
            'simple': 'Explain like I am 10 years old. Use very simple words, fun analogies.',
            'medium': 'Explain at college level with clear examples and real-world applications.',
            'expert': 'Give a deep expert-level explanation with technical details, nuances, and edge cases.'
        }
        prompt = (f"{lang_note} {level_map.get(level,'')}\n"
                 f"Topic: {topic}\n"
                 f"Context from syllabus: {syllabus_text[:500]}\n\n"
                 "Format your answer with:\n"
                 "🔹 What is it?\n🔹 How does it work?\n🔹 Real-world example\n🔹 Key points to remember\n🔹 Common mistakes to avoid")
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}], max_tokens=1000)
        return jsonify({"explanation": response.choices[0].message.content})
    except Exception as e:
        return jsonify({"error": str(e)})

@app.route('/summarize_text', methods=['POST'])
def summarize_text():
    data = request.json
    text = data.get('text', '')
    style = data.get('style', 'short')
    lang = data.get('lang', 'en')
    try:
        lang_note = "Reply in Gujarati." if lang=='gu' else "Reply in Hindi." if lang=='hi' else "Reply in English."
        style_map = {
            'bullet': 'Create a concise bullet-point summary with ▸ symbol before each point.',
            'short': 'Write a very short 3-4 sentence paragraph summary.',
            'detailed': 'Write a detailed comprehensive summary covering all key points.',
            'exam': 'Extract the most important exam-relevant key points numbered 1-10.'
        }
        prompt = (f"{lang_note} {style_map.get(style,'Summarize this text.')}\n\nText:\n{text[:4000]}")
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}], max_tokens=800)
        return jsonify({"summary": response.choices[0].message.content})
    except Exception as e:
        return jsonify({"error": str(e)})

@app.route('/mnemonic', methods=['POST'])
def mnemonic():
    data = request.json
    topic = data.get('topic', '')
    lang = data.get('lang', 'en')
    syllabus_text = syllabus_storage.get("text", "")
    try:
        lang_note = "Reply in Gujarati." if lang=='gu' else "Reply in Hindi." if lang=='hi' else "Reply in English."
        prompt = (f"{lang_note} Create powerful memory tricks and mnemonics for: '{topic}'\n"
                 f"Context: {syllabus_text[:500]}\n\n"
                 "Return ONLY JSON:\n"
                 '{"topic":"...","acronym":{"word":"...","expansion":"..."},'
                 '"story":"A funny short story to remember this...","rhyme":"A short rhyme...",'
                 '"visual":"Describe a vivid visual image to remember this...","tip":"Quick exam tip..."}')
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}], max_tokens=800)
        text = response.choices[0].message.content
        match = re.search(r'\{.*\}', text, re.DOTALL)
        if match:
            return jsonify({"mnemonic": json.loads(match.group())})
        return jsonify({"error": "Failed!"})
    except Exception as e:
        return jsonify({"error": str(e)})

@app.route('/exam_predictor', methods=['POST'])
def exam_predictor():
    data = request.json
    subject = data.get('subject', '')
    exam_type = data.get('exam_type', 'university')
    syllabus_text = syllabus_storage.get("text", "")
    try:
        context = syllabus_text[:2000] if syllabus_text else subject
        prompt = (f"You are an expert exam analyst. For subject: {subject} ({exam_type} exam).\n"
                 f"Syllabus context: {context}\n\n"
                 "Predict the most likely exam questions/topics. Return ONLY JSON:\n"
                 '{"hot_topics":[{"topic":"...","probability":"95%","reason":"...","expected_marks":5}],'
                 '"sure_shot":[{"question":"...","marks":3}],'
                 '"risky_topics":["..."],'
                 '"strategy":"Quick study strategy..."}')
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}], max_tokens=1500)
        text = response.choices[0].message.content
        match = re.search(r'\{.*\}', text, re.DOTALL)
        if match:
            return jsonify({"prediction": json.loads(match.group())})
        return jsonify({"error": "Failed!"})
    except Exception as e:
        return jsonify({"error": str(e)})

@app.route('/formula_finder', methods=['POST'])
def formula_finder():
    data = request.json
    subject = data.get('subject', '')
    syllabus_text = syllabus_storage.get("text", "")
    try:
        context = syllabus_text[:2000] if syllabus_text else subject
        prompt = (f"Extract or generate all important formulas/definitions/laws for: {subject}\n"
                 f"Context: {context}\n\n"
                 "Return ONLY JSON:\n"
                 '[{"name":"Formula Name","formula":"F = ma","unit":"Newton","use":"When to use this","example":"e.g. 2kg x 3m/s²"}]')
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}], max_tokens=1500)
        text = response.choices[0].message.content
        match = re.search(r'\[.*\]', text, re.DOTALL)
        if match:
            return jsonify({"formulas": json.loads(match.group())})
        return jsonify({"error": "Failed!"})
    except Exception as e:
        return jsonify({"error": str(e)})

@app.route('/daily_challenge', methods=['POST'])
def daily_challenge():
    data = request.json
    difficulty = data.get('difficulty', 'medium')
    syllabus_text = syllabus_storage.get("text", "")
    try:
        context = syllabus_text[:1500] if syllabus_text else "general knowledge"
        prompt = (f"Create a {difficulty} daily study challenge question based on: {context}\n"
                 "Return ONLY JSON:\n"
                 '{"question":"...","type":"mcq or open","options":["A","B","C","D"],"answer":"...","explanation":"...","xp":50,"hint":"...","fun_fact":"..."}')
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}], max_tokens=600)
        text = response.choices[0].message.content
        match = re.search(r'\{.*\}', text, re.DOTALL)
        if match:
            return jsonify({"challenge": json.loads(match.group())})
        return jsonify({"error": "Failed!"})
    except Exception as e:
        return jsonify({"error": str(e)})

@app.route('/compare_concepts', methods=['POST'])
def compare_concepts():
    data = request.json
    concept1 = data.get('concept1', '')
    concept2 = data.get('concept2', '')
    lang = data.get('lang', 'en')
    try:
        lang_note = "Reply in Gujarati." if lang=='gu' else "Reply in Hindi." if lang=='hi' else "Reply in English."
        prompt = (f"{lang_note} Compare these two concepts in detail: '{concept1}' vs '{concept2}'\n"
                 "Return ONLY JSON:\n"
                 '{"concept1":{"name":"...","definition":"...","advantages":["..."],"use_cases":["..."]},'
                 '"concept2":{"name":"...","definition":"...","advantages":["..."],"use_cases":["..."]},'
                 '"key_differences":[{"aspect":"...","c1":"...","c2":"..."}],'
                 '"when_to_use":"...","memory_tip":"..."}')
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}], max_tokens=1200)
        text = response.choices[0].message.content
        match = re.search(r'\{.*\}', text, re.DOTALL)
        if match:
            return jsonify({"comparison": json.loads(match.group())})
        return jsonify({"error": "Failed!"})
    except Exception as e:
        return jsonify({"error": str(e)})

if __name__ == "__main__":
    app.run(debug=True)