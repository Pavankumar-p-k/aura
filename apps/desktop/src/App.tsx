import React, { useState, useEffect } from 'react';
import { Brain, Upload, Search, Database, Settings, CheckCircle, XCircle, Activity, Clock, User } from 'lucide-react';
import { ResourceUpload } from './components/ResourceUpload';
import { AcademicSearch } from './components/AcademicSearch';
import { ConceptGraph } from './components/ConceptGraph';
import { MemoryDashboard } from './components/MemoryDashboard';
import { BenchmarkGraph } from './components/BenchmarkGraph';
import { PredictionDashboard } from './components/PredictionDashboard';

const API_BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000';

interface Subject {
  id: string;
  name: string;
}

interface Student {
  id: string;
  name: string;
  email: string;
}

interface HealthStatus {
  status: string;
  version: string;
  services: {
    postgres: string;
    qdrant: string;
    redis: string;
    ollama: string;
  };
}

function App() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [activeTab, setActiveTab] = useState('resources');
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [selectedSubject, setSelectedSubject] = useState<string>('');
  const [students, setStudents] = useState<Student[]>([]);
  const [activeStudentId, setActiveStudentId] = useState('00000000-0000-0000-0000-000000000000');

  const fetchHealth = () => {
    fetch(`${API_BASE}/health`)
      .then(res => res.json())
      .then(data => {
        setHealth(data);
        setLoading(false);
      })
      .catch(err => {
        console.error('Backend unreachable:', err);
        setHealth(null);
        setLoading(false);
      });
  };

  const fetchSubjects = () => {
    fetch(`${API_BASE}/api/subjects`)
      .then(res => res.json())
      .then(data => {
        setSubjects(data);
        if (data.length > 0 && !selectedSubject) {
          setSelectedSubject(data[0].id);
        }
      })
      .catch(err => console.error('Failed to fetch subjects:', err));
  };

  const fetchStudents = () => {
    fetch(`${API_BASE}/api/memory/students`)
      .then(res => res.json())
      .then(data => {
        if (Array.isArray(data) && data.length > 0) {
          setStudents(data);
          if (!data.find(s => s.id === activeStudentId)) {
            setActiveStudentId(data[0].id);
          }
        }
      })
      .catch(() => {
        setStudents([{ id: '00000000-0000-0000-0000-000000000000', name: 'Default Student', email: 'default@aura.local' }]);
      });
  };

  useEffect(() => {
    fetchHealth();
    fetchSubjects();
    fetchStudents();
    const interval = setInterval(fetchHealth, 5000);
    return () => clearInterval(interval);
  }, []);

  const StatusIcon = ({ status }: { status: string }) => {
    if (status === 'connected') return <CheckCircle size={16} color="#10b981" />;
    return <XCircle size={16} color="#ef4444" />;
  };

  return (
    <div className="container">
      <nav className="sidebar">
        <div className="logo">
          <Brain size={32} color="#4f46e5" />
          <span>AURA OS</span>
        </div>
        <ul className="nav-links">
          <li 
            className={activeTab === 'resources' ? 'active' : ''} 
            onClick={() => setActiveTab('resources')}
          >
            <Upload size={20} /> Resources
          </li>
          <li 
            className={activeTab === 'search' ? 'active' : ''} 
            onClick={() => setActiveTab('search')}
          >
            <Search size={20} /> Academic Search
          </li>
          <li 
            className={activeTab === 'graph' ? 'active' : ''} 
            onClick={() => setActiveTab('graph')}
          >
            <Database size={20} /> Concept Graph
          </li>
          <li 
            className={activeTab === 'memory' ? 'active' : ''} 
            onClick={() => setActiveTab('memory')}
          >
            <Clock size={20} /> Memory
          </li>
          <li 
            className={activeTab === 'predictions' ? 'active' : ''} 
            onClick={() => setActiveTab('predictions')}
          >
            <Activity size={20} /> Predictions
          </li>
          <li 
            className={activeTab === 'benchmark' ? 'active' : ''} 
            onClick={() => setActiveTab('benchmark')}
          >
            <Activity size={20} /> Benchmark
          </li>
          <li 
            className={activeTab === 'settings' ? 'active' : ''} 
            onClick={() => setActiveTab('settings')}
          >
            <Settings size={20} /> Settings
          </li>
        </ul>
      </nav>
      <main className="content">
        <header>
          <div>
            <h1>AURA Cognitive OS</h1>
            <div className="subject-selector">
              <label>Subject: </label>
              <select 
                value={selectedSubject} 
                onChange={e => setSelectedSubject(e.target.value)}
              >
                {subjects.map(s => (
                  <option key={s.id} value={s.id}>{s.name}</option>
                ))}
              </select>
            </div>
            <p className="subtitle">Production-Grade Student Environment</p>
          </div>
          <div className={`status-badge ${health?.status === 'healthy' ? 'healthy' : 'unhealthy'}`}>
            <Activity size={16} />
            Backend: {health ? `ONLINE (${health.version})` : 'OFFLINE'}
          </div>
        </header>
        
        {activeTab === 'resources' && <ResourceUpload subjectId={selectedSubject} apiBase={API_BASE} />}
        {activeTab === 'search' && <AcademicSearch subjectId={selectedSubject} apiBase={API_BASE} />}
        {activeTab === 'graph' && <ConceptGraph subjectId={selectedSubject} studentId={activeStudentId} apiBase={API_BASE} />}
        {activeTab === 'memory' && <MemoryDashboard studentId={activeStudentId} apiBase={API_BASE} />}
        {activeTab === 'predictions' && <PredictionDashboard studentId={activeStudentId} subjectId={selectedSubject} apiBase={API_BASE} />}
        {activeTab === 'benchmark' && <BenchmarkGraph apiBase={API_BASE} />}
        
        {activeTab === 'settings' && (
          <section className="dashboard">
            <div className="grid">
              <div className="card">
                <h3>Infrastructure Health</h3>
                <div className="status-list">
                  <div className="status-item">
                    <span>PostgreSQL</span>
                    <StatusIcon status={health?.services.postgres || 'disconnected'} />
                  </div>
                  <div className="status-item">
                    <span>Qdrant (Vector)</span>
                    <StatusIcon status={health?.services.qdrant || 'disconnected'} />
                  </div>
                  <div className="status-item">
                    <span>Redis (Cache)</span>
                    <StatusIcon status={health?.services.redis || 'disconnected'} />
                  </div>
                  <div className="status-item">
                    <span>Ollama (LLM)</span>
                    <StatusIcon status={health?.services.ollama || 'disconnected'} />
                  </div>
                </div>
              </div>

              <div className="card">
                <h3>Student Profile</h3>
                <div className="status-list">
                  <div className="status-item">
                    <span>Active Student</span>
                    <span style={{ fontWeight: 600, fontSize: 13 }}>
                      <User size={14} style={{ marginRight: 4 }} />
                      {students.find(s => s.id === activeStudentId)?.name || 'Unknown'}
                    </span>
                  </div>
                  <div className="status-item">
                    <span>Student ID</span>
                    <code style={{ fontSize: 11, color: '#64748b' }}>{activeStudentId.slice(0, 8)}...</code>
                  </div>
                </div>
                {students.length > 1 && (
                  <div style={{ marginTop: 12 }}>
                    <label style={{ fontSize: 12, color: '#64748b', display: 'block', marginBottom: 6 }}>
                      Switch Student:
                    </label>
                    <select
                      value={activeStudentId}
                      onChange={e => setActiveStudentId(e.target.value)}
                      style={{
                        width: '100%', padding: '8px 12px', borderRadius: 8,
                        border: '1px solid var(--border)', fontSize: 13,
                      }}
                    >
                      {students.map(s => (
                        <option key={s.id} value={s.id}>{s.name} ({s.email})</option>
                      ))}
                    </select>
                  </div>
                )}
              </div>

              <div className="card">
                <h3>System Readiness</h3>
                <p>
                  {health?.status === 'healthy' 
                    ? "All systems nominal."
                    : "Infrastructure is being initialized. Check Docker containers."}
                </p>
                {health?.status === 'healthy' && (
                  <div className="readiness-marker">ALL SYSTEMS NOMINAL</div>
                )}
              </div>
            </div>
          </section>
        )}
      </main>
    </div>
  );
}

export default App;
