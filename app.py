import os
import random
import sqlite3
from collections import Counter
from flask import Flask, jsonify, request, Response, send_file
from flask_cors import CORS
import pathlib
import io
import json
import time
import logging

try:
    from fpdf import FPDF
except Exception:
    FPDF = None

try:
    import docx
except Exception:
    docx = None

try:
    import PyPDF2
except Exception:
    PyPDF2 = None

app = Flask(__name__, static_folder='dist', static_url_path='')
CORS(app)

DB_PATH = os.path.join(os.path.dirname(__file__), 'interview.db')
UPLOAD_DIR = os.path.join(os.path.dirname(__file__), 'uploads')
os.makedirs(UPLOAD_DIR, exist_ok=True)

logging.basicConfig(level=logging.INFO)

TECH_QUESTIONS = [
    'Explain the difference between a process and a thread in operating systems.',
    'How does a hash table work, and what makes it efficient?',
    'Describe the CAP theorem and how it applies to distributed databases.',
    'What is a REST API, and how does it differ from GraphQL?',
    'How do you prevent race conditions in concurrent programming?',
    'Explain how garbage collection works in managed runtimes like Java or .NET.',
    'What are the trade-offs between SQL and NoSQL databases?',
    'How would you design a scalable notification system for millions of users?',
    'Explain the principles behind load balancing and health checks.',
    'Describe how caching improves application performance and where to place caches.',
    'What is OAuth and how is it used for authorization?',
    'How do you secure sensitive data in transit and at rest?',
    'Explain the concept of microservices and their key advantages and challenges.',
    'How does a CDN improve content delivery for global users?',
    'What are the differences between synchronous and asynchronous programming?',
    'Describe a time complexity difference between quicksort and mergesort.'
]


def init_db():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS responses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            question TEXT NOT NULL,
            answer TEXT NOT NULL,
            score INTEGER NOT NULL,
            confidence INTEGER NOT NULL,
            feedback TEXT NOT NULL,
            summary TEXT NOT NULL,
            strengths TEXT NOT NULL,
            improvements TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    conn.commit()
    # resume analyses table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS resume_analyses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filename TEXT,
            skills TEXT,
            estimated_years INTEGER,
            summary TEXT,
            recommendations TEXT,
            raw_text TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    conn.close()


init_db()


@app.get('/api/questions')
def get_questions():
    count_arg = request.args.get('count', type=int)
    count = count_arg if count_arg and count_arg > 0 else 12
    count = min(count, len(TECH_QUESTIONS))
    questions = random.sample(TECH_QUESTIONS, count)
    return jsonify({
        'questions': questions,
        'total_available': len(TECH_QUESTIONS)
    })


@app.post('/api/interview/submit')
def submit_answer():
    payload = request.get_json(silent=True) or {}
    question = (payload.get('question') or '').strip()
    answer = (payload.get('answer') or '').strip()

    if not question or not answer:
        return jsonify({'error': 'Question and answer are required'}), 400

    score, confidence, feedback, summary, strengths, improvements, metrics = evaluate_answer(question, answer)

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute(
        '''
        INSERT INTO responses (question, answer, score, confidence, feedback, summary, strengths, improvements)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''',
        (question, answer, score, confidence, feedback, summary, strengths, improvements)
    )
    conn.commit()
    conn.close()

    return jsonify({
        'score': score,
        'confidence': confidence,
        'feedback': feedback,
        'summary': summary,
        'strengths': strengths,
        'improvements': improvements,
        'metrics': metrics
    })


@app.get('/api/reports')
def get_reports():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute('SELECT score, confidence, strengths, improvements FROM responses ORDER BY created_at DESC')
    rows = cursor.fetchall()
    conn.close()

    if not rows:
        return jsonify({
            'summary': 'No interview responses yet. Practice a few answers to build your report.',
            'average_score': 0,
            'average_confidence': 0,
            'responses': 0,
            'details': {
                'common_strength': '',
                'common_improvement': '',
                'score_distribution': {
                    'min': 0,
                    'max': 0
                }
            }
        })

    scores = [row[0] for row in rows]
    confidences = [row[1] for row in rows]
    total_responses = len(rows)
    average_score = round(sum(scores) / total_responses, 1)
    average_confidence = round(sum(confidences) / total_responses, 1)

    strengths = [row[2] for row in rows if row[2]]
    improvements = [row[3] for row in rows if row[3]]

    return jsonify({
        'summary': 'Your practice history shows steady progress. Keep refining structure, clarity, and confidence.',
        'average_score': average_score,
        'average_confidence': average_confidence,
        'responses': total_responses,
        'details': {
            'common_strength': Counter(strengths).most_common(1)[0][0] if strengths else 'No strength data yet',
            'common_improvement': Counter(improvements).most_common(1)[0][0] if improvements else 'No improvement data yet',
            'score_distribution': {
                'min': min(scores),
                'max': max(scores)
            }
        }
    })


@app.get('/api/reports/details')
def get_report_details():
    """Return recent response records for per-question review."""
    limit = request.args.get('limit', default=50, type=int)
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute(
        'SELECT id, question, answer, score, confidence, feedback, summary, strengths, improvements, created_at FROM responses ORDER BY created_at DESC LIMIT ?',
        (limit,)
    )
    rows = cursor.fetchall()
    conn.close()

    items = []
    for r in rows:
        items.append({
            'id': r[0],
            'question': r[1],
            'answer': r[2],
            'score': r[3],
            'confidence': r[4],
            'feedback': r[5],
            'summary': r[6],
            'strengths': r[7],
            'improvements': r[8],
            'created_at': r[9]
        })

    return jsonify({'items': items})


@app.get('/api/reports/csv')
def get_report_csv():
    """Return a CSV export of recorded responses."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute('SELECT id, question, answer, score, confidence, feedback, summary, strengths, improvements, created_at FROM responses ORDER BY created_at DESC')
    rows = cursor.fetchall()
    conn.close()

    # Build CSV
    import io, csv
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['id', 'question', 'answer', 'score', 'confidence', 'feedback', 'summary', 'strengths', 'improvements', 'created_at'])
    for r in rows:
        writer.writerow([r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9]])

    csv_data = output.getvalue()
    return Response(csv_data, mimetype='text/csv', headers={"Content-Disposition": "attachment; filename=interview_responses.csv"})


@app.post('/api/interview/upload_audio')
def upload_audio():
    # Accepts multipart file under 'audio'
    if 'audio' not in request.files:
        return jsonify({'error': 'No audio file provided'}), 400
    return jsonify({'error': 'Audio upload removed'}), 410


@app.post('/api/transcribe')
def transcribe_audio():
    return jsonify({'error': 'Transcription endpoint removed'}), 410


@app.post('/api/resume/upload')
def upload_resume():
    if 'resume' not in request.files:
        return jsonify({'error': 'No resume file provided'}), 400
    f = request.files['resume']
    filename = f.filename or 'resume_' + str(random.randint(1000, 9999))
    save_path = os.path.join(UPLOAD_DIR, filename)
    try:
        f.save(save_path)
        logging.info(f'Resume saved to {save_path}')
    except Exception:
        logging.exception('Failed to save resume')
        return jsonify({'error': 'Failed to save resume file'}), 500

    # Extract text
    text = ''
    lower = filename.lower()
    try:
        if lower.endswith('.pdf') and PyPDF2:
            with open(save_path, 'rb') as fh:
                reader = PyPDF2.PdfReader(fh)
                for page in reader.pages:
                    text += page.extract_text() or ''
        elif lower.endswith('.docx') and docx:
            doc = docx.Document(save_path)
            for p in doc.paragraphs:
                text += p.text + '\n'
        else:
            with open(save_path, 'r', encoding='utf-8', errors='ignore') as fh:
                text = fh.read()
    except Exception:
        logging.exception('Error extracting text from resume')
        text = ''

    lower_text = (text or '').lower()

    # Extract emails and phones
    import re
    emails = re.findall(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}', text)
    phones = re.findall(r'\+?\d[\d\s\-()]{7,}\d', text)

    # Skills matching
    skill_bank = ['python', 'java', 'c++', 'c#', 'javascript', 'typescript', 'react', 'angular', 'vue', 'node', 'express', 'flask', 'django', 'sql', 'postgres', 'mysql', 'mongodb', 'docker', 'kubernetes', 'aws', 'azure', 'gcp', 'linux', 'git', 'html', 'css', 'tensorflow', 'pytorch']
    found_skills = []
    for s in skill_bank:
        if re.search(r'\b' + re.escape(s) + r'\b', lower_text):
            found_skills.append(s)

    # Education keywords
    education = []
    edu_keywords = ['bachelor', 'master', 'b.sc', 'b.s.', 'm.sc', 'msc', 'phd', 'university', 'college']
    for k in edu_keywords:
        if k in lower_text:
            education.append(k)

    # Estimate years experience
    years = 0
    m = re.search(r'(\d+)\s+years', lower_text)
    if m:
        try:
            years = int(m.group(1))
        except Exception:
            years = 0
    else:
        # try since YEAR
        m2 = re.search(r'since\s+(20\d{2}|19\d{2})', lower_text)
        if m2:
            try:
                start = int(m2.group(1))
                years = max(0, int(time.localtime().tm_year) - start)
            except Exception:
                years = 0

    # Keywords / summary
    top_keywords = []
    words = re.findall(r"[a-zA-Z0-9+#]+", lower_text)
    freq = {}
    for w in words:
        if len(w) > 2:
            freq[w] = freq.get(w, 0) + 1
    sorted_kw = sorted(freq.items(), key=lambda x: x[1], reverse=True)
    for k, v in sorted_kw[:10]:
        top_keywords.append(k)

    # Scoring heuristic
    score = 50
    score += min(30, len(found_skills) * 4)
    score += min(20, years * 2)
    if education:
        score += 5
    score = max(0, min(100, score))

    recommendations = []
    if not found_skills:
        recommendations.append('Add a dedicated skills section with specific technologies and tools.')
    if years < 2:
        recommendations.append('Emphasize projects, internships, and quantifiable results to demonstrate impact.')
    if len(top_keywords) > 0:
        recommendations.append('Consider tailoring your resume to target roles by highlighting the most frequent keywords relevant to the job.')

    summary = f"Detected {len(found_skills)} skills, estimated {years} years experience, score {score}."

    result = {
        'filename': filename,
        'emails': list(set(emails)),
        'phones': list(set(phones)),
        'skills': found_skills,
        'education': education,
        'estimated_years_experience': years,
        'top_keywords': top_keywords,
        'score': score,
        'summary': summary,
        'recommendations': recommendations,
        'raw_text_sample': (text or '')[:1000]
    }

    # Persist analysis
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute(
            'INSERT INTO resume_analyses (filename, skills, estimated_years, summary, recommendations, raw_text) VALUES (?, ?, ?, ?, ?, ?)',
            (filename, json.dumps(found_skills), years, summary, json.dumps(recommendations), (text or '')[:4000])
        )
        rid = cursor.lastrowid
        conn.commit()
        conn.close()
        result['id'] = rid
    except Exception:
        logging.exception('Failed to persist resume analysis')
        result['id'] = None

    return jsonify(result)


@app.get('/api/resume/report/<int:rid>')
def get_resume_report(rid):
    if FPDF is None:
        return jsonify({'error': 'PDF generation library not available on server'}), 500

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute('SELECT id, filename, skills, estimated_years, summary, recommendations, raw_text, created_at FROM resume_analyses WHERE id = ?', (rid,))
    row = cursor.fetchone()
    conn.close()

    if not row:
        return jsonify({'error': 'Report not found'}), 404

    # helper to sanitize text for FPDF (built-in fonts expect latin-1)
    def _safe(s):
        try:
            return (s or '')
        except Exception:
            return ''

    def _safe_latin(s):
        try:
            t = (s or '').encode('latin-1', errors='replace').decode('latin-1')
            # break very long unbroken words so FPDF can wrap lines
            import re
            def _chunk_long(m):
                w = m.group(0)
                return ' '.join([w[i:i+60] for i in range(0, len(w), 60)])
            t = re.sub(r'\S{60,}', _chunk_long, t)
            return t
        except Exception:
            return (s or '')

    # Build PDF using fpdf
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font('Helvetica', 'B', 16)
    pdf.cell(0, 10, _safe_latin(f'Resume Analysis Report - ID {row[0]}'), ln=True)
    pdf.ln(4)
    pdf.set_font('Helvetica', '', 11)
    pdf.cell(0, 8, _safe_latin(f'Filename: {row[1]}'), ln=True)
    skills = json.loads(row[2]) if row[2] else []
    pdf.cell(0, 8, _safe_latin(f'Detected skills: {", ".join(skills)}'), ln=True)
    pdf.cell(0, 8, _safe_latin(f'Estimated years experience: {row[3]}'), ln=True)
    pdf.ln(6)
    pdf.set_font('Helvetica', 'B', 12)
    pdf.cell(0, 8, 'Summary:', ln=True)
    pdf.set_font('Helvetica', '', 11)
    # write summary with manual wrapping
    import textwrap
    summary_text = _safe_latin(row[4] or '')
    for line in textwrap.wrap(summary_text, width=90):
        pdf.cell(0, 7, line, ln=True)
    pdf.ln(4)
    pdf.set_font('Helvetica', 'B', 12)
    pdf.cell(0, 8, 'Recommendations:', ln=True)
    pdf.set_font('Helvetica', '', 11)
    recs = json.loads(row[5]) if row[5] else []
    for r in recs:
        for line in textwrap.wrap(_safe_latin(f'- {r}'), width=90):
            pdf.cell(0, 7, line, ln=True)
    pdf.ln(4)
    pdf.set_font('Helvetica', 'B', 12)
    pdf.cell(0, 8, 'Text sample:', ln=True)
    pdf.set_font('Helvetica', '', 10)
    raw_text = _safe_latin(row[6] or '')
    for line in textwrap.wrap(raw_text, width=100):
        pdf.cell(0, 6, line, ln=True)

    out = pdf.output(dest='S')
    if isinstance(out, (bytes, bytearray)):
        buf = io.BytesIO(out)
    else:
        buf = io.BytesIO(out.encode('latin-1'))
    buf.seek(0)
    return send_file(buf, mimetype='application/pdf', as_attachment=True, download_name=f'resume_report_{rid}.pdf')


@app.get('/')
def serve_frontend():
    return app.send_static_file('index.html')


@app.get('/<path:path>')
def serve_frontend_paths(path):
    if os.path.exists(os.path.join(app.static_folder, path)):
        return app.send_static_file(path)
    return app.send_static_file('index.html')


def evaluate_answer(question, answer):
    words = len(answer.split())
    detail_score = min(100, 45 + min(words, 40))
    structure_score = 100 if 'because' in answer.lower() or 'example' in answer.lower() else 70
    confidence_score = 65 + min(25, max(0, words - 10))

    score = int(round((detail_score * 0.4) + (structure_score * 0.3) + (confidence_score * 0.3)))
    score = max(40, min(100, score))

    confidence = min(100, max(45, int(round((confidence_score + score) / 2))))

    feedback = 'Your answer was clear and relevant, with room to improve structure and specificity.'
    summary = 'The response shows solid understanding and good pacing, but stronger examples would make it more persuasive.'
    strengths = 'Clear intent, relevant content, coherent delivery.'
    improvements = 'Add a concise example, explain impact, and end with a strong closing statement.'

    if words < 12:
        feedback = 'Your answer could be more detailed to fully address the prompt.'
        summary = 'The response is brief; adding context and examples will increase impact.'
        improvements = 'Expand with one concrete example, mention the result, and include a brief conclusion.'
    elif 'i think' in answer.lower() or 'maybe' in answer.lower():
        feedback = 'Your answer would sound stronger with more decisive language.'
        summary = 'The content is relevant, but confidence and directness can be improved.'
        improvements = 'Use assertive phrasing, avoid hedging, and speak with measurable outcomes.'

    return score, confidence, feedback, summary, strengths, improvements, {
        'word_count': words,
        'structure_score': structure_score,
        'detail_score': detail_score,
        'confidence_score': confidence_score
    }


if __name__ == '__main__':
    app.run(debug=True, host='127.0.0.1', port=5000)
