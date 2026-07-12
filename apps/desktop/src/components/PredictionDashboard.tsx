import React, { useState, useEffect } from 'react';
import { Brain, TrendingUp, Search, ChevronDown, ChevronUp, AlertTriangle, BarChart3 } from 'lucide-react';

interface Reason {
  factor: string;
  label: string;
  detail: string;
  weight: string;
  value: number;
}

interface Prediction {
  concept_id: string;
  concept_name: string;
  score: number;
  frequency: number;
  pagerank: number;
  weakness: number;
  strength: number;
  coverage: number;
  chunk_count: number;
  exam_question_count: number;
  mastery_score: number | null;
  forgetting_risk: number | null;
  last_reviewed: string | null;
  quiz_passed: number;
  quiz_failed: number;
  confusion_flagged: boolean;
  reasons: Reason[];
}

const scoreColor = (s: number): string => {
  if (s >= 0.6) return '#10b981';
  if (s >= 0.4) return '#f59e0b';
  return '#ef4444';
};

const MiniBar: React.FC<{ label: string; value: number; color: string }> = ({ label, value, color }) => (
  <div style={{ marginBottom: 6 }}>
    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, color: '#94a3b8', marginBottom: 2 }}>
      <span>{label}</span>
      <span>{(value * 100).toFixed(0)}%</span>
    </div>
    <div style={{ height: 6, background: '#1e293b', borderRadius: 3, overflow: 'hidden' }}>
      <div style={{ height: '100%', width: `${value * 100}%`, background: color, borderRadius: 3, transition: 'width 0.3s' }} />
    </div>
  </div>
);

const PredictionCard: React.FC<{ p: Prediction; rank: number }> = ({ p, rank }) => {
  const [expanded, setExpanded] = useState(false);
  const color = scoreColor(p.score);
  const negReasons = p.reasons.filter(r => r.weight === 'negative');
  const posReasons = p.reasons.filter(r => r.weight === 'positive');

  return (
    <div style={{
      background: '#0f172a', border: '1px solid #1e293b', borderRadius: 12,
      marginBottom: 12, overflow: 'hidden',
    }}>
      <div
        onClick={() => setExpanded(!expanded)}
        style={{ padding: '14px 18px', cursor: 'pointer', display: 'flex', alignItems: 'center', gap: 14 }}
      >
        <div style={{
          width: 44, height: 44, borderRadius: 10, display: 'flex',
          alignItems: 'center', justifyContent: 'center', fontWeight: 700, fontSize: 16,
          background: `${color}20`, color: color, flexShrink: 0,
        }}>
          {rank}
        </div>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ fontWeight: 600, fontSize: 14, color: '#e2e8f0', marginBottom: 2 }}>{p.concept_name}</div>
          <div style={{ display: 'flex', gap: 12, fontSize: 11, color: '#64748b' }}>
            {p.chunk_count > 0 && <span>{p.chunk_count} chunks</span>}
            {p.exam_question_count > 0 && <span>{p.exam_question_count} exam qs</span>}
            {p.quiz_passed + p.quiz_failed > 0 && <span>{p.quiz_passed}p/{p.quiz_failed}f</span>}
            {p.mastery_score !== null && <span>Mastery: {(p.mastery_score * 100).toFixed(0)}%</span>}
            {negReasons.length > 0 && <AlertTriangle size={13} color="#ef4444" style={{ marginLeft: 'auto' }} />}
          </div>
        </div>
        <div style={{ textAlign: 'right', flexShrink: 0 }}>
          <div style={{ fontSize: 22, fontWeight: 700, color }}>{(p.score * 100).toFixed(0)}</div>
          <div style={{ fontSize: 10, color: '#64748b', textTransform: 'uppercase', letterSpacing: 1 }}>Score</div>
        </div>
        {expanded ? <ChevronUp size={18} color="#64748b" /> : <ChevronDown size={18} color="#64748b" />}
      </div>

      {expanded && (
        <div style={{ padding: '0 18px 14px', borderTop: '1px solid #1e293b', paddingTop: 14 }}>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10, marginBottom: 14 }}>
            <MiniBar label="Frequency" value={p.frequency} color="#6366f1" />
            <MiniBar label="PageRank" value={p.pagerank} color="#8b5cf6" />
            <MiniBar label="Mastery (Strength)" value={p.strength} color="#10b981" />
            <MiniBar label="Coverage" value={p.coverage} color="#06b6d4" />
          </div>

          <div style={{ fontWeight: 500, fontSize: 12, color: '#94a3b8', marginBottom: 8 }}>Why this score?</div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {p.reasons.map((r, i) => (
              <div key={i} style={{
                display: 'flex', alignItems: 'flex-start', gap: 8,
                fontSize: 12, padding: '6px 10px', borderRadius: 6,
                background: r.weight === 'negative' ? '#450a0a20' : r.weight === 'positive' ? '#064e3b20' : '#1e293b50',
              }}>
                <span style={{
                  fontSize: 10, fontWeight: 600, padding: '1px 6px', borderRadius: 3,
                  background: r.weight === 'negative' ? '#ef444420' : r.weight === 'positive' ? '#10b98120' : '#64748b20',
                  color: r.weight === 'negative' ? '#ef4444' : r.weight === 'positive' ? '#10b981' : '#94a3b8',
                  whiteSpace: 'nowrap', marginTop: 1,
                }}>
                  {r.weight === 'negative' ? 'WEAK' : r.weight === 'positive' ? 'STRONG' : 'INFO'}
                </span>
                <span style={{ color: '#cbd5e1' }}>{r.detail}</span>
              </div>
            ))}
            {p.reasons.length === 0 && (
              <div style={{ fontSize: 12, color: '#64748b', fontStyle: 'italic' }}>
                No specific reasons yet. More data needed.
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};

interface PredictionDashboardProps {
  studentId: string;
  subjectId: string;
  apiBase: string;
}

export const PredictionDashboard: React.FC<PredictionDashboardProps> = ({ studentId, subjectId, apiBase }) => {
  const [predictions, setPredictions] = useState<Prediction[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!subjectId) return;
    setLoading(true);
    fetch(`${apiBase}/api/exam/predictions/${subjectId}/${studentId}`)
      .then(res => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json();
      })
      .then(data => {
        setPredictions(data.predictions || []);
        setLoading(false);
      })
      .catch(err => {
        console.error('Failed to load predictions:', err);
        setError(err.message);
        setLoading(false);
      });
  }, [subjectId, studentId]);

  const filtered = predictions.filter(p =>
    p.concept_name.toLowerCase().includes(search.toLowerCase())
  );

  if (!subjectId) {
    return (
      <section className="dashboard">
        <div className="card" style={{ textAlign: 'center', padding: 32 }}>
          <BarChart3 size={40} color="#64748b" style={{ marginBottom: 12 }} />
          <h3>Exam Intelligence Predictions</h3>
          <p style={{ color: '#64748b', fontSize: 13 }}>Select a subject to view prediction scores.</p>
        </div>
      </section>
    );
  }

  if (loading) {
    return (
      <section className="dashboard">
        <div className="card" style={{ textAlign: 'center', padding: 32 }}>
          <div className="loading-spinner" />
          <p style={{ color: '#64748b', marginTop: 12 }}>Computing prediction scores...</p>
        </div>
      </section>
    );
  }

  if (error) {
    return (
      <section className="dashboard">
        <div className="card" style={{ textAlign: 'center', padding: 32 }}>
          <AlertTriangle size={40} color="#ef4444" style={{ marginBottom: 12 }} />
          <h3>Failed to Load Predictions</h3>
          <p style={{ color: '#ef4444', fontSize: 13 }}>{error}</p>
        </div>
      </section>
    );
  }

  const avgScore = predictions.reduce((s, p) => s + p.score, 0) / predictions.length;
  const high = predictions.filter(p => p.score >= 0.6).length;
  const medium = predictions.filter(p => p.score >= 0.4 && p.score < 0.6).length;
  const low = predictions.filter(p => p.score < 0.4).length;

  return (
    <section className="dashboard">
      <div className="grid">
        <div className="card">
          <h3 style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <BarChart3 size={18} color="#6366f1" />
            Exam Intelligence
          </h3>
          <p style={{ color: '#64748b', fontSize: 13, marginTop: 4 }}>
            {predictions.length} concepts scored &mdash; prediction = 0.35F + 0.25PR + 0.25S + 0.15C
          </p>
        </div>

        <div className="card" style={{ textAlign: 'center' }}>
          <div style={{ fontSize: 28, fontWeight: 700, color: scoreColor(avgScore) }}>
            {(avgScore * 100).toFixed(0)}%
          </div>
          <div style={{ fontSize: 11, color: '#64748b', textTransform: 'uppercase', letterSpacing: 1 }}>Average Score</div>
        </div>

        <div className="card" style={{ display: 'flex', justifyContent: 'space-around', padding: '12px 8px' }}>
          <div style={{ textAlign: 'center' }}>
            <div style={{ fontSize: 20, fontWeight: 700, color: '#10b981' }}>{high}</div>
            <div style={{ fontSize: 10, color: '#64748b' }}>HIGH</div>
          </div>
          <div style={{ textAlign: 'center' }}>
            <div style={{ fontSize: 20, fontWeight: 700, color: '#f59e0b' }}>{medium}</div>
            <div style={{ fontSize: 10, color: '#64748b' }}>MEDIUM</div>
          </div>
          <div style={{ textAlign: 'center' }}>
            <div style={{ fontSize: 20, fontWeight: 700, color: '#ef4444' }}>{low}</div>
            <div style={{ fontSize: 10, color: '#64748b' }}>LOW</div>
          </div>
        </div>
      </div>

      <div className="card" style={{ marginTop: 16 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 14 }}>
          <Search size={16} color="#64748b" />
          <input
            type="text"
            placeholder="Search concepts..."
            value={search}
            onChange={e => setSearch(e.target.value)}
            style={{
              flex: 1, background: '#0f172a', border: '1px solid #1e293b',
              borderRadius: 8, padding: '8px 12px', color: '#e2e8f0', fontSize: 13,
              outline: 'none',
            }}
          />
          <span style={{ fontSize: 11, color: '#64748b' }}>{filtered.length} of {predictions.length}</span>
        </div>

        {filtered.length === 0 ? (
          <div style={{ textAlign: 'center', padding: 32, color: '#64748b', fontSize: 13 }}>
            No concepts match your search.
          </div>
        ) : (
          filtered.map((p, i) => <PredictionCard key={p.concept_id} p={p} rank={predictions.indexOf(p) + 1} />)
        )}
      </div>
    </section>
  );
};
