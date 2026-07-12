import React, { useState } from 'react';
import { Search, Loader2, BookOpen, ChevronRight, Quote } from 'lucide-react';

interface Source {
  resource_id: string;
  page_number: number;
  text_preview: string;
}

interface SearchResult {
  answer: string;
  sources: Source[];
}

interface AcademicSearchProps {
  subjectId: string;
  apiBase: string;
}

export const AcademicSearch: React.FC<AcademicSearchProps> = ({ subjectId, apiBase }) => {
  const [query, setQuery] = useState('');
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<SearchResult | null>(null);
  const [showSources, setShowSources] = useState(false);

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim()) return;

    setLoading(true);
    try {
      const res = await fetch(`${apiBase}/api/search/query`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ subject_id: subjectId, question: query }),
      });
      const data = await res.json();
      setResult(data);
    } catch (err) {
      console.error('Search failed:', err);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="academic-search">
      <div className="search-container card">
        <form onSubmit={handleSearch} className="search-form">
          <Search className="search-icon" size={20} />
          <input
            type="text"
            placeholder="Ask anything about your study materials..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            disabled={loading}
          />
          <button type="submit" disabled={loading || !query.trim()}>
            {loading ? <Loader2 className="animate-spin" size={18} /> : 'Search'}
          </button>
        </form>
      </div>

      {result && (
        <div className="search-results">
          <div className="card answer-card">
            <div className="answer-header">
              <BookOpen size={20} color="#4f46e5" />
              <h3>AURA Analysis</h3>
            </div>
            <div className="answer-content">
              {result.answer.split('\n').map((line, i) => (
                <p key={i}>{line}</p>
              ))}
            </div>
            
            {result.sources.length > 0 && (
              <div className="sources-toggle" onClick={() => setShowSources(!showSources)}>
                <span>{showSources ? 'Hide Evidence' : 'Show Supporting Evidence'}</span>
                <ChevronRight className={showSources ? 'rotate-90' : ''} size={16} />
              </div>
            )}
          </div>

          {showSources && (
            <div className="evidence-grid">
              {result.sources.map((source, i) => (
                <div key={i} className="card evidence-card">
                  <div className="evidence-header">
                    <Quote size={14} color="#4f46e5" />
                    <span>Source {i + 1} (Page {source.page_number})</span>
                  </div>
                  <p className="evidence-text">"{source.text_preview}..."</p>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {!result && !loading && (
        <div className="search-empty">
          <div className="prompt-suggestions">
            <p>Try asking:</p>
            <ul>
              <li>"Summarize the core concepts of this chapter"</li>
              <li>"What are the prerequisites for understanding this topic?"</li>
              <li>"Explain the relationship between [A] and [B]"</li>
            </ul>
          </div>
        </div>
      )}
    </div>
  );
};
