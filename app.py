import os
import random
import sqlite3
import hashlib
import secrets
from collections import Counter
from flask import Flask, jsonify, request, Response, send_file, session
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
app.secret_key = 'pseudohr_secret_key_change_in_prod_2024'

# Allow the Vite dev server to send cookies with API requests
CORS(app,
     origins=['http://localhost:5173', 'http://127.0.0.1:5173', 'http://localhost:5000'],
     supports_credentials=True,
     methods=['GET', 'POST', 'PUT', 'DELETE', 'OPTIONS'],
     allow_headers=['Content-Type', 'Authorization', 'Cookie'])

# Session cookie settings - Lax works fine since Vite proxies requests to Flask
app.config.update(
    SESSION_COOKIE_SAMESITE='Lax',
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=False,   # False for local http dev
    SESSION_COOKIE_PATH='/',
)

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


def hash_password(password: str) -> str:
    """SHA-256 hash with a fixed salt prefix for demo purposes."""
    salt = 'pseudohr_salt_2024'
    return hashlib.sha256((salt + password).encode()).hexdigest()


def init_db():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    # Users table for authentication
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS responses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            question TEXT NOT NULL,
            answer TEXT NOT NULL,
            score INTEGER NOT NULL,
            confidence INTEGER NOT NULL,
            feedback TEXT NOT NULL,
            summary TEXT NOT NULL,
            strengths TEXT NOT NULL,
            improvements TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    ''')
    conn.commit()

    # resume analyses table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS resume_analyses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            filename TEXT,
            skills TEXT,
            estimated_years INTEGER,
            summary TEXT,
            recommendations TEXT,
            raw_text TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    ''')
    conn.commit()

    # ── Schema migrations: safely add missing columns to existing tables ──────
    def _add_column_if_missing(table, column, col_type):
        cursor.execute(f"PRAGMA table_info({table})")
        cols = [row[1] for row in cursor.fetchall()]
        if column not in cols:
            cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}")
            conn.commit()
            logging.info(f"Migration: added column '{column}' to table '{table}'")

    _add_column_if_missing('responses', 'user_id', 'INTEGER')
    _add_column_if_missing('resume_analyses', 'user_id', 'INTEGER')
    _add_column_if_missing('resume_analyses', 'filename', 'TEXT')
    _add_column_if_missing('resume_analyses', 'skills', 'TEXT')
    _add_column_if_missing('resume_analyses', 'estimated_years', 'INTEGER')
    _add_column_if_missing('resume_analyses', 'summary', 'TEXT')
    _add_column_if_missing('resume_analyses', 'recommendations', 'TEXT')
    _add_column_if_missing('resume_analyses', 'raw_text', 'TEXT')
    _add_column_if_missing('resume_analyses', 'created_at', 'TIMESTAMP DEFAULT CURRENT_TIMESTAMP')

    conn.close()


init_db()


# ─── Auth helpers ────────────────────────────────────────────────────────────

def get_current_user():
    """Return user dict if logged in, else None."""
    user_id = session.get('user_id')
    if not user_id:
        return None
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute('SELECT id, username, email FROM users WHERE id = ?', (user_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    return {'id': row[0], 'username': row[1], 'email': row[2]}


def require_auth():
    """Return (user, error_response) tuple. If error_response is not None, return it immediately."""
    user = get_current_user()
    if not user:
        return None, (jsonify({'error': 'Authentication required. Please log in.'}), 401)
    return user, None


# ─── Auth endpoints ───────────────────────────────────────────────────────────

@app.post('/api/auth/register')
def register():
    payload = request.get_json(silent=True) or {}
    username = (payload.get('username') or '').strip()
    email = (payload.get('email') or '').strip().lower()
    password = payload.get('password') or ''

    if not username or not email or not password:
        return jsonify({'error': 'Username, email, and password are required.'}), 400

    if len(username) < 3:
        return jsonify({'error': 'Username must be at least 3 characters.'}), 400

    if len(password) < 6:
        return jsonify({'error': 'Password must be at least 6 characters.'}), 400

    if '@' not in email:
        return jsonify({'error': 'Please enter a valid email address.'}), 400

    password_hash = hash_password(password)

    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute(
            'INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)',
            (username, email, password_hash)
        )
        user_id = cursor.lastrowid
        conn.commit()
        conn.close()
    except sqlite3.IntegrityError as e:
        if 'username' in str(e):
            return jsonify({'error': 'Username already taken. Please choose another.'}), 409
        elif 'email' in str(e):
            return jsonify({'error': 'Email already registered. Please log in.'}), 409
        return jsonify({'error': 'Registration failed. Please try again.'}), 409

    session['user_id'] = user_id
    return jsonify({'message': 'Account created successfully!', 'username': username}), 201


@app.post('/api/auth/login')
def login():
    payload = request.get_json(silent=True) or {}
    identifier = (payload.get('username') or payload.get('email') or '').strip()
    password = payload.get('password') or ''

    if not identifier or not password:
        return jsonify({'error': 'Username/email and password are required.'}), 400

    password_hash = hash_password(password)

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute(
        'SELECT id, username, email FROM users WHERE (username = ? OR email = ?) AND password_hash = ?',
        (identifier, identifier.lower(), password_hash)
    )
    row = cursor.fetchone()
    conn.close()

    if not row:
        return jsonify({'error': 'Invalid credentials. Please check your username/email and password.'}), 401

    session['user_id'] = row[0]
    return jsonify({'message': 'Logged in successfully!', 'username': row[1], 'email': row[2]})


@app.post('/api/auth/logout')
def logout():
    session.clear()
    return jsonify({'message': 'Logged out successfully.'})


@app.get('/api/auth/me')
def me():
    user = get_current_user()
    if not user:
        return jsonify({'error': 'Not authenticated'}), 401
    return jsonify(user)


# ─── Questions ────────────────────────────────────────────────────────────────

@app.get('/api/questions')
def get_questions():
    user, err = require_auth()
    if err:
        return err
    count_arg = request.args.get('count', type=int)
    count = count_arg if count_arg and count_arg > 0 else 12
    count = min(count, len(TECH_QUESTIONS))
    questions = random.sample(TECH_QUESTIONS, count)
    return jsonify({
        'questions': questions,
        'total_available': len(TECH_QUESTIONS)
    })


# ─── Interview submit ─────────────────────────────────────────────────────────

@app.post('/api/interview/submit')
def submit_answer():
    user, err = require_auth()
    if err:
        return err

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
        INSERT INTO responses (user_id, question, answer, score, confidence, feedback, summary, strengths, improvements)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''',
        (user['id'], question, answer, score, confidence, feedback, summary, strengths, improvements)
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


# ─── Reports ─────────────────────────────────────────────────────────────────

@app.get('/api/reports')
def get_reports():
    user, err = require_auth()
    if err:
        return err

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute(
        'SELECT score, confidence, strengths, improvements FROM responses WHERE user_id = ? ORDER BY created_at DESC',
        (user['id'],)
    )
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
    user, err = require_auth()
    if err:
        return err

    limit = request.args.get('limit', default=50, type=int)
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute(
        'SELECT id, question, answer, score, confidence, feedback, summary, strengths, improvements, created_at FROM responses WHERE user_id = ? ORDER BY created_at DESC LIMIT ?',
        (user['id'], limit)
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
    user, err = require_auth()
    if err:
        return err

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute(
        'SELECT id, question, answer, score, confidence, feedback, summary, strengths, improvements, created_at FROM responses WHERE user_id = ? ORDER BY created_at DESC',
        (user['id'],)
    )
    rows = cursor.fetchall()
    conn.close()

    import csv
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['id', 'question', 'answer', 'score', 'confidence', 'feedback', 'summary', 'strengths', 'improvements', 'created_at'])
    for r in rows:
        writer.writerow([r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9]])

    csv_data = output.getvalue()
    return Response(csv_data, mimetype='text/csv', headers={"Content-Disposition": "attachment; filename=interview_responses.csv"})


# ─── Audio (removed) ─────────────────────────────────────────────────────────

@app.post('/api/interview/upload_audio')
def upload_audio():
    return jsonify({'error': 'Audio upload removed'}), 410


@app.post('/api/transcribe')
def transcribe_audio():
    return jsonify({'error': 'Transcription endpoint removed'}), 410


# ─── Resume ──────────────────────────────────────────────────────────────────

@app.post('/api/resume/upload')
def upload_resume():
    user, err = require_auth()
    if err:
        return err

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

    import re
    emails = re.findall(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}', text)
    phones = re.findall(r'\+?\d[\d\s\-()]{7,}\d', text)

    skill_bank = ['python', 'java', 'c++', 'c#', 'javascript', 'typescript', 'react', 'angular', 'vue', 'node', 'express', 'flask', 'django', 'sql', 'postgres', 'mysql', 'mongodb', 'docker', 'kubernetes', 'aws', 'azure', 'gcp', 'linux', 'git', 'html', 'css', 'tensorflow', 'pytorch']
    found_skills = []
    for s in skill_bank:
        if re.search(r'\b' + re.escape(s) + r'\b', lower_text):
            found_skills.append(s)

    education = []
    edu_keywords = ['bachelor', 'master', 'b.sc', 'b.s.', 'm.sc', 'msc', 'phd', 'university', 'college']
    for k in edu_keywords:
        if k in lower_text:
            education.append(k)

    years = 0
    m = re.search(r'(\d+)\s+years', lower_text)
    if m:
        try:
            years = int(m.group(1))
        except Exception:
            years = 0
    else:
        m2 = re.search(r'since\s+(20\d{2}|19\d{2})', lower_text)
        if m2:
            try:
                start = int(m2.group(1))
                years = max(0, int(time.localtime().tm_year) - start)
            except Exception:
                years = 0

    top_keywords = []
    words = re.findall(r"[a-zA-Z0-9+#]+", lower_text)
    freq = {}
    for w in words:
        if len(w) > 2:
            freq[w] = freq.get(w, 0) + 1
    sorted_kw = sorted(freq.items(), key=lambda x: x[1], reverse=True)
    for k, v in sorted_kw[:10]:
        top_keywords.append(k)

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

    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute(
            'INSERT INTO resume_analyses (user_id, filename, skills, estimated_years, summary, recommendations, raw_text) VALUES (?, ?, ?, ?, ?, ?, ?)',
            (user['id'], filename, json.dumps(found_skills), years, summary, json.dumps(recommendations), (text or '')[:4000])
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
    user, err = require_auth()
    if err:
        return err

    if FPDF is None:
        return jsonify({'error': 'PDF generation library not available on server'}), 500

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute(
        'SELECT id, filename, skills, estimated_years, summary, recommendations, raw_text, created_at FROM resume_analyses WHERE id = ? AND user_id = ?',
        (rid, user['id'])
    )
    row = cursor.fetchone()
    conn.close()

    if not row:
        return jsonify({'error': 'Report not found'}), 404

    def _safe_latin(s):
        try:
            t = (s or '').encode('latin-1', errors='replace').decode('latin-1')
            import re
            def _chunk_long(m):
                w = m.group(0)
                return ' '.join([w[i:i+60] for i in range(0, len(w), 60)])
            t = re.sub(r'\S{60,}', _chunk_long, t)
            return t
        except Exception:
            return (s or '')

    import textwrap
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font('Helvetica', 'B', 16)
    pdf.cell(0, 10, _safe_latin(f'Resume Analysis Report - ID {row[0]}'))
    pdf.ln(12)
    pdf.set_font('Helvetica', '', 11)
    pdf.cell(0, 8, _safe_latin(f'Filename: {row[1]}'))
    pdf.ln(9)
    skills = json.loads(row[2]) if row[2] else []
    pdf.cell(0, 8, _safe_latin(f'Detected skills: {", ".join(skills)}'))
    pdf.ln(9)
    pdf.cell(0, 8, _safe_latin(f'Estimated years experience: {row[3]}'))
    pdf.ln(12)
    pdf.set_font('Helvetica', 'B', 12)
    pdf.cell(0, 8, 'Summary:')
    pdf.ln(9)
    pdf.set_font('Helvetica', '', 11)
    summary_text = _safe_latin(row[4] or '')
    for line in textwrap.wrap(summary_text, width=90):
        pdf.cell(0, 7, line)
        pdf.ln(7)
    pdf.ln(5)
    pdf.set_font('Helvetica', 'B', 12)
    pdf.cell(0, 8, 'Recommendations:')
    pdf.ln(9)
    pdf.set_font('Helvetica', '', 11)
    recs = json.loads(row[5]) if row[5] else []
    for r in recs:
        for line in textwrap.wrap(_safe_latin(f'- {r}'), width=90):
            pdf.cell(0, 7, line)
            pdf.ln(7)
    pdf.ln(5)
    pdf.set_font('Helvetica', 'B', 12)
    pdf.cell(0, 8, 'Resume Text Sample:')
    pdf.ln(9)
    pdf.set_font('Helvetica', '', 10)
    raw_text = _safe_latin(row[6] or '')
    for line in textwrap.wrap(raw_text, width=100):
        pdf.cell(0, 6, line)
        pdf.ln(6)

    # fpdf2: output() returns bytes directly (dest='S' was removed in fpdf2)
    pdf_bytes = pdf.output()
    buf = io.BytesIO(pdf_bytes)
    buf.seek(0)
    return send_file(buf, mimetype='application/pdf', as_attachment=True, download_name=f'resume_report_{rid}.pdf')


# ─── Frontend serving ─────────────────────────────────────────────────────────

@app.get('/')
def serve_frontend():
    return app.send_static_file('index.html')


@app.get('/<path:path>')
def serve_frontend_paths(path):
    if os.path.exists(os.path.join(app.static_folder, path)):
        return app.send_static_file(path)
    return app.send_static_file('index.html')


# ─── Answer Knowledge Base ────────────────────────────────────────────────────
# Each entry maps question keywords → evaluation criteria.
# 'required'  : concepts that MUST be present for a passing answer (each hit = major score)
# 'optional'  : bonus concepts that add depth
# 'wrong'     : anti-patterns / misconceptions that reduce score
# 'model_hint': used to build the "correct answer" summary shown in feedback

QUESTION_RUBRICS = [
    {
        'match': ['process', 'thread', 'operating'],
        'required': [
            (['process', 'program', 'instance', 'running'], 'A process is an independent program in execution with its own memory space.'),
            (['thread', 'lightweight', 'execution unit'], 'A thread is a lightweight unit of execution within a process.'),
            (['memory', 'address space', 'isolation', 'separate'], 'Processes have isolated memory; threads share the same address space.'),
            (['context switch', 'overhead', 'faster', 'slower'], 'Context switching between threads is cheaper than between processes.'),
        ],
        'optional': [
            ['ipc', 'inter-process', 'pipe', 'socket', 'shared memory'],
            ['concurrency', 'parallel', 'multi-core'],
            ['fork', 'spawn', 'create'],
        ],
        'wrong': ['thread has its own memory', 'process is faster than thread'],
        'model_summary': 'A process is an independent program with its own memory space; a thread is a lightweight unit within a process sharing that memory. Processes are more isolated but context-switching is costlier. Threads are efficient but require synchronization.',
    },
    {
        'match': ['hash table', 'hash'],
        'required': [
            (['hash function', 'hashing', 'key', 'hash code'], 'A hash function maps keys to array indices.'),
            (['array', 'bucket', 'slot', 'index'], 'Data is stored in buckets/slots indexed by the hash value.'),
            (['collision', 'chaining', 'probing', 'open addressing'], 'Collision resolution (chaining or open addressing) handles key conflicts.'),
            (['o(1)', 'constant time', 'average', 'amortized'], 'Average-case O(1) lookup makes hash tables efficient.'),
        ],
        'optional': [
            ['load factor', 'rehash', 'resize'],
            ['worst case', 'o(n)', 'degenerate'],
            ['dictionary', 'map', 'associative'],
        ],
        'wrong': ['always o(1)', 'no collision', 'sorted'],
        'model_summary': 'A hash table uses a hash function to map keys to array indices (buckets). Collisions are resolved via chaining or open addressing. Average O(1) lookup is achieved; performance degrades with a high load factor.',
    },
    {
        'match': ['cap theorem', 'cap', 'distributed database'],
        'required': [
            (['consistency', 'consistent'], 'Consistency: every read receives the most recent write.'),
            (['availability', 'available'], 'Availability: every request receives a (non-error) response.'),
            (['partition', 'partition tolerance', 'network partition'], 'Partition tolerance: the system continues operating despite network splits.'),
            (['trade-off', 'only two', 'choose two', 'cannot have all three'], 'The CAP theorem states you can only fully guarantee two of the three properties.'),
        ],
        'optional': [
            ['cp', 'ap', 'ca'],
            ['cassandra', 'mongodb', 'zookeeper', 'hbase'],
            ['eventual consistency', 'strong consistency'],
        ],
        'wrong': ['all three always', 'cap means three guarantees simultaneously'],
        'model_summary': 'CAP theorem: a distributed system can guarantee at most two of Consistency, Availability, and Partition Tolerance simultaneously. Real-world systems choose CP (consistent+partition-tolerant) or AP (available+partition-tolerant) based on use-case priorities.',
    },
    {
        'match': ['rest api', 'rest', 'graphql'],
        'required': [
            (['rest', 'representational state transfer', 'stateless', 'http'], 'REST is a stateless architectural style using standard HTTP methods.'),
            (['graphql', 'query language', 'single endpoint', 'flexible query'], 'GraphQL uses a single endpoint with flexible, client-defined queries.'),
            (['over-fetching', 'under-fetching', 'multiple endpoints', 'fixed response'], 'REST can over/under-fetch; GraphQL returns exactly what is requested.'),
            (['endpoint', 'resource', 'url', 'route'], 'REST exposes multiple resource-based endpoints; GraphQL has one.'),
        ],
        'optional': [
            ['mutation', 'subscription', 'schema', 'type system'],
            ['versioning', 'v1', 'v2'],
            ['caching', 'http cache', 'get'],
        ],
        'wrong': ['rest and graphql are same', 'graphql is not a query language'],
        'model_summary': 'REST is a stateless HTTP-based architecture with multiple resource endpoints and fixed responses. GraphQL uses a single endpoint where clients specify exactly the data they need, eliminating over/under-fetching at the cost of HTTP caching complexity.',
    },
    {
        'match': ['race condition', 'concurrent', 'prevent'],
        'required': [
            (['race condition', 'shared resource', 'simultaneous', 'timing'], 'A race condition occurs when two threads access a shared resource simultaneously with at least one writing.'),
            (['mutex', 'lock', 'synchronization', 'synchronized'], 'Mutexes/locks ensure only one thread accesses a critical section at a time.'),
            (['atomic', 'atomicity', 'atomic operation'], 'Atomic operations complete without interruption, preventing partial updates.'),
            (['deadlock', 'avoid', 'ordering', 'prevention'], 'Deadlocks can be avoided by consistent lock ordering or using timeouts.'),
        ],
        'optional': [
            ['semaphore', 'monitor', 'condition variable'],
            ['volatile', 'memory model', 'visibility'],
            ['immutable', 'thread-safe', 'concurrent collections'],
        ],
        'wrong': ['race condition only in single thread', 'locks not needed'],
        'model_summary': 'Race conditions arise when multiple threads access shared mutable state simultaneously. Prevention strategies: mutexes/locks for critical sections, atomic operations, immutable data, and careful lock ordering to prevent deadlocks.',
    },
    {
        'match': ['garbage collection', 'managed runtime', 'java', '.net'],
        'required': [
            (['garbage collection', 'gc', 'automatic memory', 'heap'], 'GC automatically reclaims heap memory no longer referenced by the program.'),
            (['mark', 'sweep', 'mark-and-sweep', 'reachable', 'roots'], 'Mark-and-sweep: GC marks all reachable objects from roots, then sweeps unreachable ones.'),
            (['generation', 'generational', 'young', 'old', 'eden'], 'Generational GC separates short-lived (young/eden) and long-lived (old) objects for efficiency.'),
            (['pause', 'stop-the-world', 'latency', 'throughput'], 'GC introduces stop-the-world pauses which can affect application latency.'),
        ],
        'optional': [
            ['reference counting', 'cycle', 'circular reference'],
            ['concurrent gc', 'g1', 'cms', 'zgc', 'shenandoah'],
            ['finalize', 'destructor', 'dispose'],
        ],
        'wrong': ['gc runs in real time without pause', 'manual memory in java'],
        'model_summary': 'GC automatically frees heap memory by identifying unreachable objects. Mark-and-sweep traces from GC roots. Generational GC optimizes by collecting short-lived objects (young gen) more frequently. Trade-off: convenience vs. GC pause latency.',
    },
    {
        'match': ['sql', 'nosql', 'trade-off'],
        'required': [
            (['sql', 'relational', 'structured', 'schema', 'acid'], 'SQL databases are relational with fixed schemas and ACID guarantees.'),
            (['nosql', 'document', 'key-value', 'flexible schema', 'schema-less'], 'NoSQL databases use flexible schemas (document, key-value, graph, column).'),
            (['acid', 'consistency', 'transaction'], 'SQL offers strong ACID transactions; NoSQL often trades this for scalability.'),
            (['horizontal scaling', 'vertical scaling', 'scale out', 'sharding'], 'NoSQL typically scales horizontally; SQL traditionally scales vertically.'),
        ],
        'optional': [
            ['mongodb', 'cassandra', 'redis', 'postgres', 'mysql'],
            ['eventual consistency', 'base'],
            ['join', 'complex query', 'aggregation'],
        ],
        'wrong': ['nosql is always better', 'sql cannot scale', 'nosql has no consistency'],
        'model_summary': 'SQL: structured data, ACID transactions, complex joins, vertical scaling. NoSQL: flexible schemas, horizontal scaling, high throughput, often eventual consistency. Choice depends on data shape, consistency needs, and scale requirements.',
    },
    {
        'match': ['notification system', 'scalable', 'millions'],
        'required': [
            (['message queue', 'queue', 'kafka', 'rabbitmq', 'pub-sub', 'event'], 'Use a message queue (Kafka, RabbitMQ) to decouple producers from consumers.'),
            (['worker', 'consumer', 'worker pool', 'horizontal scaling'], 'Horizontally scaled workers consume and dispatch notifications.'),
            (['push', 'fcm', 'apns', 'websocket', 'email', 'sms', 'channel'], 'Multiple delivery channels (push, email, SMS, WebSocket) require channel-specific workers.'),
            (['database', 'store', 'persist', 'notification log', 'status'], 'Store notification status (sent, delivered, failed) for retries and audit.'),
        ],
        'optional': [
            ['rate limiting', 'throttle', 'backpressure'],
            ['fanout', 'broadcast', 'batch'],
            ['retry', 'dead letter queue', 'idempotent'],
        ],
        'wrong': ['single server for all notifications', 'synchronous notification to all users'],
        'model_summary': 'Design: API layer → message queue (Kafka) → channel-specific worker pools (push/email/SMS) → delivery. Store notification logs with status for retries. Use fanout patterns for broadcasts, rate limiting to prevent abuse.',
    },
    {
        'match': ['load balancing', 'health check'],
        'required': [
            (['load balancer', 'distribute', 'traffic', 'requests'], 'A load balancer distributes incoming requests across multiple servers.'),
            (['round robin', 'least connections', 'ip hash', 'weighted', 'algorithm'], 'Algorithms: round-robin, least connections, IP hash, weighted distribution.'),
            (['health check', 'health probe', 'liveness', 'readiness'], 'Health checks detect unhealthy instances so traffic is routed away.'),
            (['single point of failure', 'high availability', 'fault tolerance', 'redundancy'], 'Load balancers enable high availability by removing single points of failure.'),
        ],
        'optional': [
            ['sticky session', 'session affinity', 'cookie'],
            ['layer 4', 'layer 7', 'tcp', 'http'],
            ['nginx', 'haproxy', 'aws alb', 'elb'],
        ],
        'wrong': ['load balancer has no health check', 'only one load balancer needed'],
        'model_summary': 'A load balancer distributes traffic across backend servers using algorithms (round-robin, least-conn). Health checks periodically probe instances; unhealthy ones are removed from the pool. Active-passive LB pairs eliminate LB itself as a SPOF.',
    },
    {
        'match': ['caching', 'cache', 'application performance'],
        'required': [
            (['cache', 'store', 'frequently accessed', 'in-memory'], 'Caching stores frequently accessed data in fast in-memory storage.'),
            (['cache hit', 'cache miss', 'hit rate'], 'Cache hits serve data without DB/API calls; misses fall through to the origin.'),
            (['invalidation', 'eviction', 'ttl', 'lru', 'stale'], 'Cache invalidation (TTL, LRU eviction) ensures stale data is not served.'),
            (['where', 'cdn', 'reverse proxy', 'application layer', 'database', 'client'], 'Cache layers: client, CDN, reverse proxy (Nginx), application, database query cache.'),
        ],
        'optional': [
            ['redis', 'memcached', 'varnish'],
            ['write-through', 'write-back', 'write-around'],
            ['cache stampede', 'thundering herd', 'warm-up'],
        ],
        'wrong': ['cache never becomes stale', 'always cache everything'],
        'model_summary': 'Caching speeds up applications by serving repeated requests from fast memory (Redis, Memcached) instead of slow storage. Place caches at CDN (static assets), reverse proxy, application, and DB layers. Invalidation strategies (TTL, LRU) prevent serving stale data.',
    },
    {
        'match': ['oauth', 'authorization'],
        'required': [
            (['oauth', 'authorization framework', 'delegated', 'third-party'], 'OAuth is a delegated authorization framework allowing third-party access without sharing passwords.'),
            (['access token', 'token', 'bearer'], 'OAuth issues access tokens to clients for accessing protected resources.'),
            (['authorization server', 'resource server', 'client', 'resource owner'], 'Roles: resource owner, client, authorization server, resource server.'),
            (['scope', 'permission', 'grant'], 'Scopes limit what data/actions the token permits.'),
        ],
        'optional': [
            ['oidc', 'openid connect', 'id token', 'authentication'],
            ['authorization code', 'pkce', 'implicit', 'client credentials'],
            ['refresh token', 'expiry'],
        ],
        'wrong': ['oauth is authentication', 'oauth replaces passwords on the server'],
        'model_summary': 'OAuth 2.0 is an authorization framework where a resource owner grants a client limited access to their data via an access token, without sharing credentials. Key flows: authorization code (+ PKCE for SPAs), client credentials for server-to-server. OAuth ≠ authentication (use OIDC for that).',
    },
    {
        'match': ['secure', 'sensitive data', 'transit', 'at rest'],
        'required': [
            (['tls', 'ssl', 'https', 'encrypt in transit', 'transit'], 'Use TLS/HTTPS to encrypt data in transit between client and server.'),
            (['encryption', 'aes', 'encrypt at rest', 'at rest'], 'Encrypt sensitive data at rest using AES-256 or database-level encryption.'),
            (['key management', 'kms', 'secret manager', 'vault'], 'Use a Key Management Service (KMS/HashiCorp Vault) to manage encryption keys.'),
            (['hashing', 'bcrypt', 'argon2', 'password', 'salt'], 'Hash passwords with bcrypt/argon2 (never store plaintext).'),
        ],
        'optional': [
            ['field-level encryption', 'column encryption'],
            ['certificate', 'ca', 'mtls', 'pinning'],
            ['gdpr', 'compliance', 'data masking', 'tokenization'],
        ],
        'wrong': ['md5 for passwords', 'http is fine for sensitive data', 'base64 is encryption'],
        'model_summary': 'In transit: enforce TLS (HTTPS, STARTTLS). At rest: AES-256 encryption for stored data, bcrypt/Argon2 for passwords. Use KMS for key rotation. Apply least-privilege access, audit logs, and data masking for compliance.',
    },
    {
        'match': ['microservices', 'concept', 'advantages', 'challenges'],
        'required': [
            (['microservices', 'independent', 'small service', 'single responsibility'], 'Microservices decompose a system into small, independently deployable services.'),
            (['independent deployment', 'deploy', 'release'], 'Each service can be deployed independently, enabling faster releases.'),
            (['scalability', 'scale independently', 'horizontal'], 'Individual services can be scaled independently based on demand.'),
            (['network', 'latency', 'distributed', 'complexity', 'challenge'], 'Challenges: increased network latency, distributed tracing, data consistency, operational complexity.'),
        ],
        'optional': [
            ['api gateway', 'service mesh', 'sidecar', 'istio'],
            ['docker', 'kubernetes', 'container', 'orchestration'],
            ['saga', 'event sourcing', 'cqrs'],
        ],
        'wrong': ['microservices have no drawbacks', 'all systems should use microservices'],
        'model_summary': 'Microservices split a monolith into focused, independently deployable services. Advantages: independent scaling, technology diversity, fault isolation, faster deployments. Challenges: network overhead, distributed tracing, data consistency across services, operational complexity.',
    },
    {
        'match': ['cdn', 'content delivery', 'global users'],
        'required': [
            (['cdn', 'content delivery network', 'edge', 'pop', 'point of presence'], 'A CDN caches content at geographically distributed edge nodes (PoPs).'),
            (['latency', 'closer', 'geographic', 'proximity'], 'Serving content from the nearest edge reduces latency for global users.'),
            (['static', 'static assets', 'html', 'css', 'js', 'images'], 'CDNs primarily accelerate delivery of static assets (JS, CSS, images, video).'),
            (['origin', 'origin server', 'cache hit', 'pull'], 'On a cache miss, the edge fetches from origin and caches for subsequent requests.'),
        ],
        'optional': [
            ['ttl', 'cache control', 'invalidation', 'purge'],
            ['ddos', 'security', 'waf', 'tls termination'],
            ['cloudfront', 'cloudflare', 'fastly', 'akamai'],
        ],
        'wrong': ['cdn replaces database', 'cdn increases latency', 'cdn only works in one country'],
        'model_summary': 'A CDN caches static and dynamic content at globally distributed edge nodes. Requests are routed to the nearest PoP, reducing latency. Cache misses fall through to origin. CDNs also absorb DDoS, handle TLS termination, and reduce origin server load.',
    },
    {
        'match': ['synchronous', 'asynchronous', 'programming'],
        'required': [
            (['synchronous', 'blocking', 'sequential', 'waits'], 'Synchronous code executes sequentially; each operation blocks until complete.'),
            (['asynchronous', 'non-blocking', 'concurrent', 'does not wait'], 'Asynchronous code does not block; other work continues while waiting for I/O.'),
            (['callback', 'promise', 'async await', 'future', 'event loop'], 'Async patterns: callbacks, Promises, async/await, Futures, event loops.'),
            (['i/o bound', 'io bound', 'performance', 'throughput', 'responsiveness'], 'Async improves throughput for I/O-bound tasks (network, disk) without extra threads.'),
        ],
        'optional': [
            ['thread pool', 'event-driven', 'reactor pattern'],
            ['cpu bound', 'multiprocessing', 'parallel'],
            ['node', 'asyncio', 'goroutine', 'rx'],
        ],
        'wrong': ['async is always faster', 'synchronous is always bad', 'async is the same as parallel'],
        'model_summary': 'Synchronous: blocking, sequential execution. Asynchronous: non-blocking — a thread continues other work while waiting for I/O results (via callbacks, Promises, async/await). Async excels for I/O-bound workloads; CPU-bound work still benefits from parallelism (threads/processes).',
    },
    {
        'match': ['quicksort', 'mergesort', 'time complexity'],
        'required': [
            (['quicksort', 'quick sort', 'o(n log n)', 'average'], 'Quicksort has average O(n log n) time complexity.'),
            (['mergesort', 'merge sort', 'o(n log n)', 'guaranteed', 'worst case'], 'Mergesort guarantees O(n log n) in all cases (best, average, worst).'),
            (['quicksort', 'worst case', 'o(n^2)', 'o(n2)', 'pivot', 'already sorted'], 'Quicksort degrades to O(n²) in worst case (e.g., already-sorted array with bad pivot).'),
            (['space', 'in-place', 'o(n)', 'memory', 'auxiliary'], 'Quicksort is in-place O(log n) space; Mergesort needs O(n) auxiliary space.'),
        ],
        'optional': [
            ['stable', 'unstable', 'stability'],
            ['partition', 'pivot selection', 'median of three'],
            ['timsort', 'heapsort', 'introsort'],
        ],
        'wrong': ['mergesort is o(n^2)', 'quicksort always o(n log n)', 'quicksort is stable'],
        'model_summary': 'Quicksort: avg O(n log n), worst O(n²) with bad pivots, in-place, unstable. Mergesort: always O(n log n), O(n) extra space, stable. Practical: quicksort is faster in practice due to cache locality; mergesort preferred when stability or guaranteed O(n log n) is required.',
    },
]


def _find_rubric(question: str):
    """Return the best-matching rubric for the question, or None."""
    q_lower = question.lower()
    best = None
    best_hits = 0
    for rubric in QUESTION_RUBRICS:
        hits = sum(1 for kw in rubric['match'] if kw in q_lower)
        if hits > best_hits:
            best_hits = hits
            best = rubric
    return best if best_hits >= 1 else None


def _check_concepts(answer_lower: str, concept_groups: list) -> tuple:
    """
    For each concept group (list of synonyms), check if ANY synonym appears.
    Returns (hit_count, total_count, list_of_hit_descriptions, list_of_missed_descriptions)
    """
    hits, total = 0, 0
    hit_descs, miss_descs = [], []
    for group in concept_groups:
        keywords, description = group[0], group[1]
        total += 1
        if any(kw in answer_lower for kw in keywords):
            hits += 1
            hit_descs.append(description)
        else:
            miss_descs.append(description)
    return hits, total, hit_descs, miss_descs


def evaluate_answer(question: str, answer: str):
    """
    Evaluate an interview answer against a knowledge rubric.

    Scoring breakdown (out of 100):
      - Correctness  40 pts  — required concept coverage
      - Depth        25 pts  — optional/bonus concept coverage
      - Structure    20 pts  — length, use of examples, logical connectors
      - Confidence   15 pts  — assertive language, no heavy hedging
    """
    import re

    answer_lower = answer.lower()
    words = answer.split()
    word_count = len(words)

    rubric = _find_rubric(question)

    # ── Structure score ──────────────────────────────────────────────────────
    has_example   = bool(re.search(r'\b(example|for instance|such as|e\.g\.|like|consider)\b', answer_lower))
    has_connector = bool(re.search(r'\b(because|therefore|however|whereas|while|since|thus|this means)\b', answer_lower))
    has_conclusion = bool(re.search(r'\b(overall|in summary|in conclusion|to summarize|therefore|so)\b', answer_lower))

    length_score = min(20, (word_count / 3))           # 60+ words → full 20 pts
    example_bonus  = 5 if has_example   else 0
    connector_bonus = 5 if has_connector else 0
    conclusion_bonus = 3 if has_conclusion else 0
    structure_raw = length_score + example_bonus + connector_bonus + conclusion_bonus
    structure_score = int(min(20, structure_raw))

    # ── Confidence score ─────────────────────────────────────────────────────
    hedge_words = re.findall(r'\b(i think|maybe|perhaps|i guess|i believe|probably|possibly|not sure|i don\'t know)\b', answer_lower)
    assertive_words = re.findall(r'\b(is|are|ensures|guarantees|results in|causes|enables|prevents|specifically)\b', answer_lower)
    confidence_raw = 15 - (len(hedge_words) * 3) + min(3, len(assertive_words))
    confidence_score = int(max(0, min(15, confidence_raw)))

    # ── Correctness + Depth from rubric ──────────────────────────────────────
    if rubric:
        # Correctness (required concepts) — 40 pts
        req_hits, req_total, hit_descs, miss_descs = _check_concepts(answer_lower, rubric['required'])
        correctness_score = int(round((req_hits / max(req_total, 1)) * 40))

        # Depth (optional concepts) — 25 pts
        opt_hits = sum(
            1 for group in rubric['optional']
            if any(kw in answer_lower for kw in group)
        )
        opt_total = max(len(rubric['optional']), 1)
        depth_score = int(round((opt_hits / opt_total) * 25))

        # Anti-pattern penalty
        misconceptions_found = [wp for wp in rubric['wrong'] if wp in answer_lower]
        penalty = len(misconceptions_found) * 8

        total_score = correctness_score + depth_score + structure_score + confidence_score - penalty
        total_score = max(10, min(100, total_score))

        # ── Determine verdict ─────────────────────────────────────────────────
        coverage_pct = req_hits / max(req_total, 1)
        if coverage_pct >= 0.75:
            verdict = 'correct'
        elif coverage_pct >= 0.5:
            verdict = 'partial'
        else:
            verdict = 'incorrect'

        # ── Build feedback string ─────────────────────────────────────────────
        if verdict == 'correct':
            feedback = (
                f'✅ Good answer! You covered {req_hits}/{req_total} key concepts. '
                + (f'You also demonstrated depth by mentioning bonus topics. ' if opt_hits > 0 else '')
                + ('Your examples and structured reasoning strengthened the response.' if has_example else '')
            )
        elif verdict == 'partial':
            feedback = (
                f'⚠️ Partially correct. You addressed {req_hits}/{req_total} required concepts. '
                f'Missing: {miss_descs[0] if miss_descs else "key details"}. '
                'Broaden your answer to cover all the core ideas.'
            )
        else:
            feedback = (
                f'❌ Needs improvement. Only {req_hits}/{req_total} core concepts were covered. '
                'Review the key topics below and rebuild your answer around them.'
            )

        if misconceptions_found:
            feedback += f' ⚠️ Caution: your answer contains a common misconception — please review your understanding here.'

        # ── Strengths ─────────────────────────────────────────────────────────
        if hit_descs:
            strengths = 'Correctly covered: ' + '; '.join(hit_descs[:3]) + '.'
        else:
            strengths = 'No core concepts were identified in the answer.'
        if opt_hits > 0:
            strengths += f' Also showed depth with {opt_hits} bonus concept(s).'

        # ── Improvements ─────────────────────────────────────────────────────
        improvement_parts = []
        for d in miss_descs[:3]:
            improvement_parts.append(d)
        if not has_example:
            improvement_parts.append('Add a concrete real-world example.')
        if not has_connector:
            improvement_parts.append('Use logical connectors (because, therefore, whereas) to link ideas.')
        if hedge_words:
            improvement_parts.append('Replace hedging phrases ("I think", "maybe") with confident, direct statements.')
        if misconceptions_found:
            improvement_parts.append('Correct the misconception found in your answer.')
        improvements = ' | '.join(improvement_parts) if improvement_parts else 'Excellent answer — consider adding more depth with optional concepts.'

        # ── Summary ──────────────────────────────────────────────────────────
        summary = (
            f'Score breakdown — Correctness: {correctness_score}/40, '
            f'Depth: {depth_score}/25, Structure: {structure_score}/20, Confidence: {confidence_score}/15. '
            f'Model answer hint: {rubric["model_summary"]}'
        )

    else:
        # No rubric match — fall back to structural evaluation only
        correctness_score = min(40, int(word_count * 0.5))
        depth_score = min(25, int(word_count * 0.25))
        total_score = correctness_score + depth_score + structure_score + confidence_score
        total_score = max(10, min(100, total_score))

        verdict = 'partial'
        feedback = 'Answer evaluated on structure and depth (no specific rubric available for this question).'
        strengths = 'Response submitted and evaluated on general quality metrics.'
        improvements = (
            'Ensure you define key terms, explain how/why, give a concrete example, and state the trade-offs or limitations.'
        )
        summary = (
            f'Score breakdown — Structure: {structure_score}/20, Confidence: {confidence_score}/15. '
            'Tip: structure your answer as: define → explain → example → trade-offs.'
        )

    # ── Confidence display (0–100) ────────────────────────────────────────────
    display_confidence = min(100, max(30, total_score - 5 + (confidence_score * 2)))

    return total_score, display_confidence, feedback, summary, strengths, improvements, {
        'word_count': word_count,
        'structure_score': structure_score,
        'confidence_score': confidence_score,
        'correctness_score': correctness_score if rubric else None,
        'depth_score': depth_score if rubric else None,
        'verdict': verdict,
        'concepts_hit': req_hits if rubric else None,
        'concepts_total': req_total if rubric else None,
    }


if __name__ == '__main__':
    app.run(debug=True, host='127.0.0.1', port=5000)
