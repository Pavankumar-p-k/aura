import React, { useState, useEffect } from 'react';
import { Brain, AlertTriangle, Clock, TrendingUp, Search, ChevronRight, Loader2 } from 'lucide-react';

interface ReviewItem {
  concept_id: string;
  concept_name: string;
  mastery_score: number;
  easiness_factor: number;
  interval_days: number;
  next_review_at: string;
  forgetting_risk: number;
}

interface Insight {
  id: string;
  insight_type: string;
  concept_id: string | null;
  surface_text: string | null;
  payload: any;
  generated_at: string;
}

interface VelocityPoint {
  week: string;
  concepts_reviewed: number;
}

const MasteryRing: React.FC<{ score: number; size?: number }> = ({ score, size = 48 }) => {
  const r = (size - 8) / 2;
  const circumference = 2 * Math.PI * r;
  const offset = circumference * (1 - score);
  const color = score > 0.7 ? '#10b981' : score > 0.4 ? '#f59e0b' : '#ef4444';

  return (
    <svg width={size} height={size} style={{ transform: 'rotate(-90deg)' }}>
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="#1e293b" strokeWidth={4} />
      <circle
        cx={size / 2} cy={size / 2} r={r}
        fill="none" stroke={color} strokeWidth={4}
        strokeDasharray={circumference}
        strokeDashoffset={offset}
        strokeLinecap="round"
      />
      <text
        x={size / 2} y={size / 2}
        textAnchor="middle" dominantBaseline="central"
        fill="#e2e8f0" fontSize={size * 0.28} fontWeight="bold"
        style={{ transform: 'rotate(90deg)', transformOrigin: 'center' }}
      >
        {Math.round(score * 100)}%
      </text>
    </svg>
  );
};

const MiniBarChart: React.FC<{ data: VelocityPoint[] }> = ({ data }) => {
  const max = Math.max(...data.map(d => d.concepts_reviewed), 1);
  return (
    <div className="velocity-chart">
      {data.map((point, i) => (
        <div key={i} className="bar-column" title={`${point.week}: ${point.concepts_reviewed}`}>
          <div
            className="bar"
            style={{ height: `${(point.concepts_reviewed / max) * 100}%` }}
          />
        </div>
      ))}
    </div>
  );
};

interface MemoryDashboardProps {
  studentId: string;
}

export const MemoryDashboard: React.FC<MemoryDashboardProps> = ({ studentId }) => {
  const [reviewQueue, setReviewQueue] = useState<ReviewItem[]>([]);
  const [insights, setInsights] = useState<Insight[]>([]);
  const [velocity, setVelocity] = useState<VelocityPoint[]>([]);
  const [historyQuery, setHistoryQuery] = useState('');
  const [historyResult, setHistoryResult] = useState<any[] | null>(null);
  const [loading, setLoading] = useState({ queue: true, insights: true, velocity: true, history: false });

  const fetchReviewQueue = async () => {
    try {
      const res = await fetch(`http://localhost:8000/api/memory/review-queue?student_id=${studentId}`);
      if (res.ok) setReviewQueue(await res.json());
    } catch (e) { console.error('Failed to fetch review queue:', e); }
    finally { setLoading(q => ({ ...q, queue: false })); }
  };

  const fetchInsights = async () => {
    try {
      const res = await fetch(`http://localhost:8000/api/memory/insights?student_id=${studentId}`);
      if (res.ok) setInsights(await res.json());
    } catch (e) { console.error('Failed to fetch insights:', e); }
    finally { setLoading(q => ({ ...q, insights: false })); }
  };

  const fetchVelocity = async () => {
    try {
      const res = await fetch(`http://localhost:8000/api/memory/velocity?student_id=${studentId}`);
      if (res.ok) setVelocity(await res.json());
    } catch (e) { console.error('Failed to fetch velocity:', e); }
    finally { setLoading(q => ({ ...q, velocity: false })); }
  };

  useEffect(() => {
    fetchReviewQueue();
    fetchInsights();
    fetchVelocity();
  }, []);

  const handleHistorySearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!historyQuery.trim()) return;
    setLoading(q => ({ ...q, history: true }));
    try {
      const res = await fetch(`http://localhost:8000/api/search/query`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          subject_id: studentId,
          question: `When did I first learn about ${historyQuery}?`,
        }),
      });
      if (res.ok) setHistoryResult(await res.json());
    } catch (e) { console.error('History search failed:', e); }
    finally { setLoading(q => ({ ...q, history: false })); }
  };

  const confusionAlerts = insights.filter(i => i.insight_type === 'confusion_detected');

  return (
    <div className="memory-dashboard">
      <div className="dashboard-header">
        <h2><Brain size={24} color="#4f46e5" /> Academic Memory</h2>
        <p className="subtitle">Spaced repetition, confusion tracking, and learning velocity</p>
      </div>

      <div className="grid memory-grid">
        {/* Review Queue */}
        <div className="card memory-card review-card">
          <div className="card-header">
            <Clock size={20} color="#f59e0b" />
            <h3>Due for Review ({reviewQueue.length})</h3>
          </div>
          {loading.queue ? (
            <div className="loading-spinner"><Loader2 className="animate-spin" /></div>
          ) : reviewQueue.length === 0 ? (
            <p className="empty-state">No concepts due for review. Great job!</p>
          ) : (
            <div className="review-list">
              {reviewQueue.slice(0, 10).map(item => (
                <div key={item.concept_id} className="review-item">
                  <MasteryRing score={item.mastery_score} size={40} />
                  <div className="review-info">
                    <span className="concept-name">{item.concept_name}</span>
                    <span className="review-meta">
                      Risk: {Math.round(item.forgetting_risk * 100)}% · Interval: {item.interval_days}d
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Confusion Alerts */}
        <div className="card memory-card alerts-card">
          <div className="card-header">
            <AlertTriangle size={20} color="#ef4444" />
            <h3>Confusion Alerts ({confusionAlerts.length})</h3>
          </div>
          {loading.insights ? (
            <div className="loading-spinner"><Loader2 className="animate-spin" /></div>
          ) : confusionAlerts.length === 0 ? (
            <p className="empty-state">No confusion patterns detected.</p>
          ) : (
            <div className="alert-list">
              {confusionAlerts.map(alert => (
                <div key={alert.id} className="alert-item">
                  <AlertTriangle size={16} color="#ef4444" />
                  <div className="alert-info">
                    <span className="alert-reason">{alert.surface_text || 'Repeated difficulty detected'}</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Learning Velocity */}
        <div className="card memory-card velocity-card">
          <div className="card-header">
            <TrendingUp size={20} color="#10b981" />
            <h3>Learning Velocity</h3>
          </div>
          {loading.velocity ? (
            <div className="loading-spinner"><Loader2 className="animate-spin" /></div>
          ) : velocity.length === 0 ? (
            <p className="empty-state">Not enough data yet.</p>
          ) : (
            <MiniBarChart data={velocity} />
          )}
          {velocity.length > 0 && (
            <p className="velocity-summary">
              Total: {velocity.reduce((s, v) => s + v.concepts_reviewed, 0)} concepts in 12 weeks
            </p>
          )}
        </div>

        {/* Insights Feed */}
        <div className="card memory-card insights-card">
          <div className="card-header">
            <Brain size={20} color="#8b5cf6" />
            <h3>Memory Insights</h3>
          </div>
          {loading.insights ? (
            <div className="loading-spinner"><Loader2 className="animate-spin" /></div>
          ) : insights.length === 0 ? (
            <p className="empty-state">No insights yet. Insights generate nightly.</p>
          ) : (
            <div className="insights-list">
              {insights.slice(0, 5).map(insight => (
                <div key={insight.id} className="insight-item">
                  <div className="insight-badge" data-type={insight.insight_type}>
                    {insight.insight_type.replace('_', ' ')}
                  </div>
                  <p className="insight-text">{insight.surface_text || 'No description'}</p>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* History Search */}
      <div className="card history-search-card">
        <div className="card-header">
          <Search size={20} color="#4f46e5" />
          <h3>When did I first learn...?</h3>
        </div>
        <form onSubmit={handleHistorySearch} className="history-form">
          <input
            type="text"
            placeholder='e.g. "deadlocks", "virtual memory", "process scheduling"'
            value={historyQuery}
            onChange={(e) => setHistoryQuery(e.target.value)}
            disabled={loading.history}
          />
          <button type="submit" disabled={loading.history || !historyQuery.trim()}>
            {loading.history ? <Loader2 className="animate-spin" size={16} /> : 'Search'}
          </button>
        </form>
        {historyResult && (
          <div className="history-result">
            <p>{historyResult.answer}</p>
          </div>
        )}
      </div>
    </div>
  );
};
