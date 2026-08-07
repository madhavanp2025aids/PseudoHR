import { useEffect, useMemo, useState, useCallback } from 'react';
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Title,
  Tooltip,
  Legend
} from 'chart.js';
import { Line } from 'react-chartjs-2';

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, Title, Tooltip, Legend);

const defaultQuestions = [
  'Tell me about yourself and your most relevant experience.',
  'Describe a time you solved a difficult problem under pressure.',
  'How would you explain a complex technical concept to a non-technical stakeholder?'
];

// Helper: all fetch calls include credentials (cookies for session)
const apiFetch = (url, options = {}) => {
  const hasBody = options.body !== undefined;
  const headers = {
    ...(hasBody ? { 'Content-Type': 'application/json' } : {}),
    ...(options.headers || {})
  };
  // Remove Content-Type if caller explicitly passed empty headers to override
  if (options.headers && Object.keys(options.headers).length === 0) {
    delete headers['Content-Type'];
  }
  return fetch(url, {
    credentials: 'include',
    ...options,
    headers
  });
};


function App() {
  const [authMode, setAuthMode] = useState('login'); // 'login' | 'register'
  const [user, setUser] = useState(null);           // { id, username, email }
  const [authChecked, setAuthChecked] = useState(false);

  const [loginId, setLoginId] = useState('');
  const [loginPass, setLoginPass] = useState('');
  const [authError, setAuthError] = useState('');
  const [authLoading, setAuthLoading] = useState(false);

  const [regUsername, setRegUsername] = useState('');
  const [regEmail, setRegEmail] = useState('');
  const [regPass, setRegPass] = useState('');
  const [regPass2, setRegPass2] = useState('');

  const [questions, setQuestions] = useState(defaultQuestions);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [currentPage, setCurrentPage] = useState('home');
  const [questionCount, setQuestionCount] = useState(8);
  const [reportDetails, setReportDetails] = useState(null);
  const [showDetails, setShowDetails] = useState(false);
  const [answer, setAnswer] = useState('');
  const [feedback, setFeedback] = useState(null);
  const [report, setReport] = useState(null);
  const [isLoading, setIsLoading] = useState(false);
  const [resumeFile, setResumeFile] = useState(null);
  const [resumeAnalysis, setResumeAnalysis] = useState(null);

  const currentQuestion = questions[currentIndex];

  // Check session on mount
  useEffect(() => {
    apiFetch('/api/auth/me', { headers: {} })
      .then(r => r.ok ? r.json() : null)
      .then(data => {
        if (data && data.username) setUser(data);
        setAuthChecked(true);
      })
      .catch(() => setAuthChecked(true));
  }, []);

  // Load questions when user logs in
  useEffect(() => {
    if (!user) return;
    const loadQuestions = async () => {
      try {
        const response = await apiFetch(`/api/questions?count=${questionCount}`, { headers: {} });
        if (response.status === 401) return;
        const data = await response.json();
        if (Array.isArray(data.questions) && data.questions.length) {
          setQuestions(data.questions);
          setCurrentIndex(0);
        }
      } catch (error) {
        console.error('Could not load questions', error);
      }
    };
    loadQuestions();
  }, [questionCount, user]);

  const handleLogin = async (e) => {
    e.preventDefault();
    setAuthError('');
    if (!loginId.trim() || !loginPass) {
      setAuthError('Please enter your username/email and password.');
      return;
    }
    setAuthLoading(true);
    try {
      const res = await apiFetch('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ username: loginId.trim(), password: loginPass })
      });
      const data = await res.json();
      if (!res.ok) {
        setAuthError(data.error || 'Login failed.');
      } else {
        setUser({ username: data.username, email: data.email });
        setLoginId('');
        setLoginPass('');
      }
    } catch {
      setAuthError('Could not connect to server. Please ensure the Flask server is running.');
    } finally {
      setAuthLoading(false);
    }
  };

  const handleRegister = async (e) => {
    e.preventDefault();
    setAuthError('');
    if (!regUsername.trim() || !regEmail.trim() || !regPass) {
      setAuthError('All fields are required.');
      return;
    }
    if (regPass !== regPass2) {
      setAuthError('Passwords do not match.');
      return;
    }
    setAuthLoading(true);
    try {
      const res = await apiFetch('/api/auth/register', {
        method: 'POST',
        body: JSON.stringify({ username: regUsername.trim(), email: regEmail.trim(), password: regPass })
      });
      const data = await res.json();
      if (!res.ok) {
        setAuthError(data.error || 'Registration failed.');
      } else {
        setUser({ username: data.username });
        setRegUsername(''); setRegEmail(''); setRegPass(''); setRegPass2('');
      }
    } catch {
      setAuthError('Could not connect to server. Please ensure the Flask server is running.');
    } finally {
      setAuthLoading(false);
    }
  };

  const handleLogout = async () => {
    await apiFetch('/api/auth/logout', { method: 'POST', headers: {} });
    setUser(null);
    setReport(null);
    setFeedback(null);
    setResumeAnalysis(null);
    setAnswer('');
    setCurrentPage('home');
  };

  const speakQuestion = () => {
    if (!('speechSynthesis' in window)) return;
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(currentQuestion);
    utterance.lang = 'en-US';
    window.speechSynthesis.speak(utterance);
  };

  const submitAnswer = async () => {
    if (!answer.trim()) {
      window.alert('Please type an answer before submitting.');
      return;
    }
    setIsLoading(true);
    try {
      const response = await apiFetch('/api/interview/submit', {
        method: 'POST',
        body: JSON.stringify({ question: currentQuestion, answer })
      });
      if (response.status === 401) {
        setUser(null);
        return;
      }
      const data = await response.json();
      setFeedback(data);
    } catch (error) {
      console.error(error);
      setFeedback({
        score: 0,
        confidence: 0,
        feedback: 'The backend could not be reached. Please ensure the Flask server is running.'
      });
    } finally {
      setIsLoading(false);
    }
  };

  const nextQuestion = () => {
    setFeedback(null);
    setAnswer('');
    setCurrentIndex((index) => Math.min(questions.length - 1, index + 1));
  };

  const previousQuestion = () => {
    setFeedback(null);
    setAnswer('');
    setCurrentIndex((index) => Math.max(0, index - 1));
  };

  const loadReport = async () => {
    try {
      const response = await apiFetch('/api/reports', { headers: {} });
      const data = await response.json();
      setReport(data);
    } catch (error) {
      console.error(error);
    }
  };

  const loadReportDetails = async () => {
    try {
      const response = await apiFetch('/api/reports/details?limit=50', { headers: {} });
      const data = await response.json();
      setReportDetails(data.items || []);
      setShowDetails(true);
    } catch (error) {
      console.error(error);
    }
  };

  const downloadReportCSV = async () => {
    try {
      const res = await apiFetch('/api/reports/csv', { headers: {} });
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url; a.download = 'interview_responses.csv';
      document.body.appendChild(a); a.click(); a.remove();
      URL.revokeObjectURL(url);
    } catch (error) {
      console.error('Download failed', error);
    }
  };

  const uploadResume = async () => {
    if (!resumeFile) { alert('Select a resume file first'); return; }
    const fd = new FormData();
    fd.append('resume', resumeFile, resumeFile.name);
    try {
      const res = await fetch('/api/resume/upload', { method: 'POST', body: fd, credentials: 'include' });
      const data = await res.json();
      setResumeAnalysis(data);
    } catch (err) {
      console.error(err);
      alert('Resume upload failed');
    }
  };

  const downloadResumeReport = async () => {
    if (!resumeAnalysis || !resumeAnalysis.id) return;
    try {
      const res = await apiFetch(`/api/resume/report/${resumeAnalysis.id}`, { headers: {} });
      if (!res.ok) { alert('Could not fetch PDF report'); return; }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a'); a.href = url; a.download = `resume_report_${resumeAnalysis.id}.pdf`;
      document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(url);
    } catch (err) {
      console.error(err);
      alert('Failed to download report');
    }
  };

  const downloadReportJSON = () => {
    if (!report) return;
    const blob = new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = 'report.json';
    document.body.appendChild(a); a.click(); a.remove();
    URL.revokeObjectURL(url);
  };

  const progressLabel = useMemo(() => `${currentIndex + 1}/${questions.length}`, [currentIndex, questions.length]);

  // Show loading spinner while checking session
  if (!authChecked) {
    return (
      <div className="app-shell" style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', minHeight: '100vh' }}>
        <div className="spinner"></div>
      </div>
    );
  }

  // Auth wall — show login/register if not authenticated
  if (!user) {
    return (
      <div className="auth-bg">
        <div className="auth-card">
          <div className="auth-logo">
            <span className="auth-logo-icon">🎯</span>
            <h1 className="auth-logo-text">PseudoHR</h1>
            <p className="auth-logo-sub">AI-powered interview preparation</p>
          </div>

          <div className="auth-tabs">
            <button
              className={`auth-tab ${authMode === 'login' ? 'active' : ''}`}
              onClick={() => { setAuthMode('login'); setAuthError(''); }}
            >Sign in</button>
            <button
              className={`auth-tab ${authMode === 'register' ? 'active' : ''}`}
              onClick={() => { setAuthMode('register'); setAuthError(''); }}
            >Create account</button>
          </div>

          {authError && <div className="auth-error">{authError}</div>}

          {authMode === 'login' ? (
            <form onSubmit={handleLogin} className="auth-form">
              <div className="form-group">
                <label htmlFor="login-id">Username or Email</label>
                <input
                  id="login-id"
                  type="text"
                  placeholder="Enter username or email"
                  value={loginId}
                  onChange={e => setLoginId(e.target.value)}
                  autoComplete="username"
                  required
                />
              </div>
              <div className="form-group">
                <label htmlFor="login-pass">Password</label>
                <input
                  id="login-pass"
                  type="password"
                  placeholder="Enter your password"
                  value={loginPass}
                  onChange={e => setLoginPass(e.target.value)}
                  autoComplete="current-password"
                  required
                />
              </div>
              <button type="submit" className="auth-submit" disabled={authLoading}>
                {authLoading ? 'Signing in…' : 'Sign in'}
              </button>
            </form>
          ) : (
            <form onSubmit={handleRegister} className="auth-form">
              <div className="form-group">
                <label htmlFor="reg-username">Username</label>
                <input
                  id="reg-username"
                  type="text"
                  placeholder="Choose a username (min 3 chars)"
                  value={regUsername}
                  onChange={e => setRegUsername(e.target.value)}
                  autoComplete="username"
                  required
                />
              </div>
              <div className="form-group">
                <label htmlFor="reg-email">Email</label>
                <input
                  id="reg-email"
                  type="email"
                  placeholder="your@email.com"
                  value={regEmail}
                  onChange={e => setRegEmail(e.target.value)}
                  autoComplete="email"
                  required
                />
              </div>
              <div className="form-group">
                <label htmlFor="reg-pass">Password</label>
                <input
                  id="reg-pass"
                  type="password"
                  placeholder="At least 6 characters"
                  value={regPass}
                  onChange={e => setRegPass(e.target.value)}
                  autoComplete="new-password"
                  required
                />
              </div>
              <div className="form-group">
                <label htmlFor="reg-pass2">Confirm password</label>
                <input
                  id="reg-pass2"
                  type="password"
                  placeholder="Repeat your password"
                  value={regPass2}
                  onChange={e => setRegPass2(e.target.value)}
                  autoComplete="new-password"
                  required
                />
              </div>
              <button type="submit" className="auth-submit" disabled={authLoading}>
                {authLoading ? 'Creating account…' : 'Create account'}
              </button>
            </form>
          )}
        </div>
      </div>
    );
  }

  // Main app (only shown after login)
  return (
    <div className="app-shell">
      <header className="hero">
        <div>
          <p className="eyebrow">AI-powered interview prep</p>
          <h1 className="hero-title">PseudoHR</h1>
          <p className="subtitle">Practice mock interviews with instant feedback and a personalized improvement report.</p>
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 8 }}>
          <div className="user-badge">
            <span className="user-avatar">{user.username[0].toUpperCase()}</span>
            <span>Signed in as <strong>{user.username}</strong></span>
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            <button className="secondary" onClick={loadReport}>View reports</button>
            <button className="secondary" onClick={() => setCurrentPage('resume')}>Upload resume</button>
            <button className="secondary" onClick={() => setCurrentPage('home')}>Home</button>
            <button className="secondary danger" onClick={handleLogout}>Sign out</button>
          </div>
        </div>
      </header>

      <main className="layout">
        {currentPage === 'home' ? (
          <>
            <section className="card">
              <div className="card-header">
                <h2>Live mock question</h2>
                <span className="badge">{progressLabel}</span>
              </div>
              <div className="question-count">
                <label>
                  Questions in mock test:
                  <input
                    type="number"
                    min="1"
                    max="16"
                    value={questionCount}
                    onChange={(event) => setQuestionCount(Math.max(1, Math.min(16, Number(event.target.value) || 1)))}
                  />
                </label>
              </div>
              <p className="question">{currentQuestion}</p>
              <div className="actions">
                <button onClick={speakQuestion}>▶ Play question</button>
              </div>
              <textarea
                value={answer}
                onChange={(event) => setAnswer(event.target.value)}
                placeholder="Type your answer here…"
              />
              <div className="actions">
                <button onClick={submitAnswer} disabled={isLoading}>{isLoading ? 'Evaluating…' : 'Submit answer'}</button>
                <button className="secondary" onClick={previousQuestion} disabled={currentIndex === 0}>← Previous</button>
                <button className="secondary" onClick={nextQuestion} disabled={currentIndex >= questions.length - 1}>Next →</button>
              </div>
            </section>

            <section className="card">
              <div className="card-header">
                <h2>AI feedback</h2>
                <span className="badge">Instant</span>
              </div>
              {feedback ? (
                <div className="feedback">
                  {/* Verdict banner */}
                  <div className={`verdict-banner verdict-${feedback.metrics?.verdict || 'partial'}`}>
                    {feedback.metrics?.verdict === 'correct'  && '✅ Correct'}
                    {feedback.metrics?.verdict === 'partial'  && '⚠️ Partially Correct'}
                    {feedback.metrics?.verdict === 'incorrect' && '❌ Needs Improvement'}
                    {!feedback.metrics?.verdict && '📊 Evaluated'}
                  </div>

                  {/* Score boxes */}
                  <div className="score-row">
                    <div className="score-box">
                      <div className="score-num">{feedback.score}</div>
                      <div className="score-label">Total /100</div>
                    </div>
                    <div className="score-box">
                      <div className="score-num">{feedback.confidence}</div>
                      <div className="score-label">Confidence</div>
                    </div>
                    {feedback.metrics?.concepts_total && (
                      <div className="score-box">
                        <div className="score-num">{feedback.metrics.concepts_hit}/{feedback.metrics.concepts_total}</div>
                        <div className="score-label">Concepts</div>
                      </div>
                    )}
                  </div>

                  {/* Concept coverage progress bar */}
                  {feedback.metrics?.concepts_total && (
                    <div className="concept-bar-wrap">
                      <div className="concept-bar-label">
                        Concept coverage — {feedback.metrics.concepts_hit}/{feedback.metrics.concepts_total}
                      </div>
                      <div className="concept-bar-track">
                        <div
                          className={`concept-bar-fill fill-${feedback.metrics?.verdict || 'partial'}`}
                          style={{ width: `${Math.round((feedback.metrics.concepts_hit / feedback.metrics.concepts_total) * 100)}%` }}
                        />
                      </div>
                    </div>
                  )}

                  {/* Score breakdown pills */}
                  <div className="metric-pills">
                    <span className="pill">Words: {feedback.metrics?.word_count}</span>
                    {feedback.metrics?.correctness_score != null && (
                      <span className="pill">Correctness: {feedback.metrics.correctness_score}/40</span>
                    )}
                    {feedback.metrics?.depth_score != null && (
                      <span className="pill">Depth: {feedback.metrics.depth_score}/25</span>
                    )}
                    <span className="pill">Structure: {feedback.metrics?.structure_score}/20</span>
                    <span className="pill">Confidence: {feedback.metrics?.confidence_score}/15</span>
                  </div>

                  <p><strong>Feedback:</strong> {feedback.feedback}</p>
                  <p className="strength"><strong>✓ Strengths:</strong> {feedback.strengths}</p>
                  <p className="improvement"><strong>↑ Improvements:</strong> {feedback.improvements}</p>

                  {/* Model answer summary (collapsible) */}
                  <details className="model-answer">
                    <summary>📖 View model answer hint</summary>
                    <p>{feedback.summary}</p>
                  </details>
                </div>
              ) : (
                <p className="hint">Submit an answer to receive structured coaching.</p>
              )}
            </section>
          </>
        ) : null}

        {currentPage === 'resume' ? (
          <section className="card" style={{ maxWidth: 720, margin: '1rem auto', gridColumn: '1 / -1' }}>
            <div className="card-header">
              <h2>Upload resume</h2>
              <span className="badge">Analyze &amp; report</span>
            </div>
            <div style={{ marginTop: 12 }}>
              <input type="file" accept=".pdf,.docx,.txt" className="file-input" onChange={(e) => setResumeFile(e.target.files && e.target.files[0])} />
              <div style={{ display: 'flex', gap: 8, marginTop: 12 }}>
                <button onClick={uploadResume}>Upload and analyze</button>
                <button className="secondary" onClick={downloadResumeReport} disabled={!resumeAnalysis}>Download PDF</button>
                <button className="secondary" onClick={() => setCurrentPage('home')}>← Back</button>
              </div>
              {resumeAnalysis ? (
                <div className="resume-results">
                  <p><strong>Summary:</strong> {resumeAnalysis.summary}</p>
                  <p><strong>Detected skills:</strong> {resumeAnalysis.skills.join(', ') || 'None detected'}</p>
                  <p><strong>Estimated years:</strong> {resumeAnalysis.estimated_years_experience}</p>
                  <p><strong>Score:</strong> {resumeAnalysis.score}/100</p>
                  <p><strong>Recommendations:</strong></p>
                  <ul>{resumeAnalysis.recommendations.map((r, i) => <li key={i}>{r}</li>)}</ul>
                </div>
              ) : null}
            </div>
          </section>
        ) : null}
      </main>

      {report ? (
        <section className="card report-card">
          <div className="card-header">
            <h2>Improvement report</h2>
            <span className="badge">SQLite history</span>
          </div>
          <p>{report.summary}</p>
          <div className="stats-grid">
            <div className="stat-box"><div className="stat-num">{report.average_score}</div><div className="stat-label">Avg score</div></div>
            <div className="stat-box"><div className="stat-num">{report.average_confidence}</div><div className="stat-label">Avg confidence</div></div>
            <div className="stat-box"><div className="stat-num">{report.responses}</div><div className="stat-label">Responses</div></div>
          </div>
          <div style={{ display: 'flex', gap: 8, marginTop: 12, flexWrap: 'wrap' }}>
            <button className="secondary" onClick={loadReportDetails}>View per-question details</button>
            <button className="secondary" onClick={downloadReportCSV}>Download CSV</button>
            <button className="secondary" onClick={downloadReportJSON}>Download JSON</button>
            <button className="secondary" onClick={() => { navigator.clipboard?.writeText(JSON.stringify(report)); }}>Copy JSON</button>
          </div>
          {report.details ? (
            <div className="report-details">
              <p><strong>Common strength:</strong> {report.details.common_strength}</p>
              <p><strong>Common improvement:</strong> {report.details.common_improvement}</p>
              <p><strong>Score range:</strong> {report.details.score_distribution.min} – {report.details.score_distribution.max}</p>
            </div>
          ) : null}

          {showDetails && reportDetails ? (
            <div style={{ marginTop: 12 }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                <h3>Recent responses</h3>
                <button onClick={() => { setShowDetails(false); setReportDetails(null); }} className="secondary">Close</button>
              </div>
              <div style={{ marginTop: 12 }}>
                <Line
                  data={{
                    labels: reportDetails.map((r) => r.created_at).reverse(),
                    datasets: [
                      {
                        label: 'Score',
                        data: reportDetails.map((r) => r.score).reverse(),
                        borderColor: '#4f8cff',
                        backgroundColor: 'rgba(79,140,255,0.15)'
                      },
                      {
                        label: 'Confidence',
                        data: reportDetails.map((r) => r.confidence).reverse(),
                        borderColor: '#82b4ff',
                        backgroundColor: 'rgba(130,180,255,0.12)'
                      }
                    ]
                  }}
                  options={{
                    responsive: true,
                    plugins: { legend: { position: 'top' } },
                    scales: { y: { min: 0, max: 100 } }
                  }}
                />
              </div>
              <ul>
                {reportDetails.map((it) => (
                  <li key={it.id} style={{ marginTop: 8 }}>
                    <strong>{it.question}</strong>
                    <div>Score: {it.score} — Confidence: {it.confidence} — {it.created_at}</div>
                    <details>
                      <summary>View answer &amp; feedback</summary>
                      <p>{it.answer}</p>
                      <p><strong>Feedback:</strong> {it.feedback}</p>
                      <p><strong>Summary:</strong> {it.summary}</p>
                      <p className="strength"><strong>✓ Strengths:</strong> {it.strengths}</p>
                      <p className="improvement"><strong>↑ Improvements:</strong> {it.improvements}</p>
                    </details>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </section>
      ) : null}
    </div>
  );
}

export default App;
