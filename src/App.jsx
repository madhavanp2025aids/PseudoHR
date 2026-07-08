import { useEffect, useMemo, useState } from 'react';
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

function App() {
  const [questions, setQuestions] = useState(defaultQuestions);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [currentPage, setCurrentPage] = useState('home');
  const [questionCount, setQuestionCount] = useState(8);
  const [reportDetails, setReportDetails] = useState(null);
  const [showDetails, setShowDetails] = useState(false);
  const [user, setUser] = useState(localStorage.getItem('si_user') || null);
  const [showTitleOnce, setShowTitleOnce] = useState(false);
  const [loginName, setLoginName] = useState('');
  const [loginPass, setLoginPass] = useState('');
  const [answer, setAnswer] = useState('');
  const [feedback, setFeedback] = useState(null);
  const [report, setReport] = useState(null);
  const [isLoading, setIsLoading] = useState(false);

  const currentQuestion = questions[currentIndex];

  useEffect(() => {
    const loadQuestions = async () => {
      try {
        const response = await fetch(`/api/questions?count=${questionCount}`);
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
  }, [questionCount]);

  // voice recognition removed — using typed answers and resume upload only

  const speakQuestion = () => {
    if (!('speechSynthesis' in window)) {
      return;
    }

    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(currentQuestion);
    utterance.lang = 'en-US';
    window.speechSynthesis.speak(utterance);
  };

  // speech recognition removed

  const submitAnswer = async () => {
    if (!answer.trim()) {
      window.alert('Please type an answer before submitting.');
      return;
    }

    setIsLoading(true);
    try {
      const response = await fetch('/api/interview/submit', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: currentQuestion, answer })
      });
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
      const response = await fetch('/api/reports');
      const data = await response.json();
      setReport(data);
    } catch (error) {
      console.error(error);
    }
  };

  const loadReportDetails = async () => {
    try {
      const response = await fetch('/api/reports/details?limit=50');
      const data = await response.json();
      setReportDetails(data.items || []);
      setShowDetails(true);
    } catch (error) {
      console.error(error);
    }
  };

  const downloadReportCSV = async () => {
    try {
      const res = await fetch('/api/reports/csv');
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'interview_responses.csv';
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (error) {
      console.error('Download failed', error);
    }
  };

  // audio upload and transcription removed

  // Resume upload
  const [resumeFile, setResumeFile] = useState(null);
  const [resumeAnalysis, setResumeAnalysis] = useState(null);

  const uploadResume = async () => {
    if (!resumeFile) { alert('Select a resume file first'); return; }
    const fd = new FormData();
    fd.append('resume', resumeFile, resumeFile.name);
    try {
      const res = await fetch('/api/resume/upload', { method: 'POST', body: fd });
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
      const res = await fetch(`/api/resume/report/${resumeAnalysis.id}`);
      if (!res.ok) { alert('Could not fetch PDF report'); return; }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a'); a.href = url; a.download = `resume_report_${resumeAnalysis.id}.pdf`; document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(url);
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
    a.href = url;
    a.download = 'report.json';
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  };

  const handleLogin = (e) => {
    e.preventDefault();
    // Simple client-side login for demo (no server auth)
    if (!loginName) {
      alert('Enter a username');
      return;
    }
    localStorage.setItem('si_user', loginName);
    setUser(loginName);
    // show app title once after sign-in
    setShowTitleOnce(true);
    setTimeout(() => setShowTitleOnce(false), 4000);
  };

  const handleLogout = () => {
    localStorage.removeItem('si_user');
    setUser(null);
  };

  const progressLabel = useMemo(() => `${currentIndex + 1}/${questions.length}`, [currentIndex, questions.length]);

  return (
    <div className="app-shell">
      {!user ? (
        <div className="card" style={{ maxWidth: 480, margin: '3rem auto' }}>
          <h2>Sign in</h2>
          <form onSubmit={handleLogin}>
            <div style={{ marginBottom: 8 }}>
              <label>Username</label>
              <input value={loginName} onChange={(e) => setLoginName(e.target.value)} style={{ width: '100%', padding: 8, marginTop: 4 }} />
            </div>
            <div style={{ marginBottom: 8 }}>
              <label>Password</label>
              <input type="password" value={loginPass} onChange={(e) => setLoginPass(e.target.value)} style={{ width: '100%', padding: 8, marginTop: 4 }} />
            </div>
            <div style={{ display: 'flex', gap: 8 }}>
              <button type="submit">Sign in</button>
            </div>
          </form>
          <p style={{ marginTop: 12, color: '#9fb3d9' }}>Demo login — no server-side auth. Enter any username to continue.</p>
        </div>
      ) : null}
      {user ? (
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
          <div style={{ color: '#9fb3d9', alignSelf: 'center' }}>Signed in as <strong>{user}</strong></div>
          <button className="secondary" onClick={handleLogout}>Sign out</button>
        </div>
      ) : null}
      <header className="hero">
        <div>
          <p className="eyebrow">AI-powered interview prep</p>
          {user && showTitleOnce ? <h1>PseudoHR</h1> : null}
          <p className="subtitle">
            Practice mock interviews with instant feedback and a personalized improvement report.
          </p>
        </div>
         <div style={{ display: 'flex', gap: 8 }}>
           <button className="secondary" onClick={loadReport}>View reports</button>
          <button className="secondary" onClick={() => setCurrentPage('resume')}>Upload resume</button>
           <button className="secondary" onClick={() => setCurrentPage('home')}>Home</button>
         </div>
      </header>

      <main className="layout">
        {currentPage === 'home' ? (
        <>
        <section className="card">
          <div className="card-header">
            <h2>Live mock question</h2>
            <span>{progressLabel}</span>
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
            <button onClick={speakQuestion}>Play question</button>
          </div>
          <textarea
            value={answer}
            onChange={(event) => setAnswer(event.target.value)}
            placeholder="Type your answer here..."
          />
          <div className="actions">
            <button onClick={submitAnswer} disabled={isLoading}>{isLoading ? 'Evaluating…' : 'Submit answer'}</button>
            <button className="secondary" onClick={previousQuestion} disabled={currentIndex === 0}>Previous</button>
            <button className="secondary" onClick={nextQuestion} disabled={currentIndex >= questions.length - 1}>Next question</button>
          </div>
          
        </section>

        <section className="card">
          <div className="card-header">
            <h2>AI feedback</h2>
            <span>Instant</span>
          </div>
          {feedback ? (
            <div className="feedback">
              <p><strong>Score:</strong> {feedback.score}/100</p>
              <p><strong>Confidence:</strong> {feedback.confidence}/100</p>
              <p><strong>Word count:</strong> {feedback.metrics?.word_count}</p>
              <p><strong>Structure score:</strong> {feedback.metrics?.structure_score}</p>
              <p><strong>Detail score:</strong> {feedback.metrics?.detail_score}</p>
              <p><strong>Feedback:</strong> {feedback.feedback}</p>
              <p><strong>Summary:</strong> {feedback.summary}</p>
              <p><strong>Strengths:</strong> {feedback.strengths}</p>
              <p><strong>Improvements:</strong> {feedback.improvements}</p>
            </div>
          ) : (
            <p className="hint">Submit an answer to receive structured coaching.</p>
          )}
        </section>
        </>
        ) : null}
          
          {currentPage === 'resume' ? (
            <section className="card" style={{ maxWidth: 720, margin: '1rem auto' }}>
              <div className="card-header">
                <h2>Upload resume</h2>
                <span>Analyze & download report</span>
              </div>
              <div style={{ marginTop: 12 }}>
                <input type="file" accept=".pdf,.docx,.txt" onChange={(e) => setResumeFile(e.target.files && e.target.files[0])} />
                <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
                  <button onClick={uploadResume} className="secondary">Upload and analyze</button>
                  <button onClick={downloadResumeReport} className="secondary" disabled={!resumeAnalysis}>Download analysis (PDF)</button>
                  <button onClick={() => setCurrentPage('home')} className="secondary">Back</button>
                </div>
                {resumeAnalysis ? (
                  <div style={{ marginTop: 8 }}>
                    <p><strong>Summary:</strong> {resumeAnalysis.summary}</p>
                    <p><strong>Detected skills:</strong> {resumeAnalysis.skills.join(', ')}</p>
                    <p><strong>Estimated years:</strong> {resumeAnalysis.estimated_years_experience}</p>
                    <p><strong>Recommendations:</strong></p>
                    <ul>{resumeAnalysis.recommendations.map((r,i) => <li key={i}>{r}</li>)}</ul>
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
            <span>SQLite history</span>
          </div>
          <p>{report.summary}</p>
          <ul>
            <li>Average score: {report.average_score}</li>
            <li>Average confidence: {report.average_confidence}</li>
            <li>Responses logged: {report.responses}</li>
          </ul>
          <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
            <button onClick={loadReportDetails} className="secondary">View per-question details</button>
            <button onClick={downloadReportCSV} className="secondary">Download CSV</button>
            <button onClick={() => { navigator.clipboard?.writeText(JSON.stringify(report)); }} className="secondary">Copy JSON</button>
          </div>
          {report.details ? (
            <div className="report-details">
              <p><strong>Common strength:</strong> {report.details.common_strength}</p>
              <p><strong>Common improvement:</strong> {report.details.common_improvement}</p>
              <p><strong>Score range:</strong> {report.details.score_distribution.min} - {report.details.score_distribution.max}</p>
            </div>
          ) : null}

          {showDetails && reportDetails ? (
            <div style={{ marginTop: 12 }}>
              <h3>Recent responses</h3>
              <button onClick={() => { setShowDetails(false); setReportDetails(null); }} className="secondary">Close details</button>
              <div style={{ marginTop: 12 }}>
                {/* Chart */}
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
                      <summary>View answer & feedback</summary>
                      <p>{it.answer}</p>
                      <p><strong>Feedback:</strong> {it.feedback}</p>
                      <p><strong>Summary:</strong> {it.summary}</p>
                      <p><strong>Strengths:</strong> {it.strengths}</p>
                      <p><strong>Improvements:</strong> {it.improvements}</p>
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
