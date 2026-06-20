import React, { useState, useEffect } from 'react';
import { Upload, FileText, CheckCircle, XCircle, Loader2, Trash2 } from 'lucide-react';

interface Resource {
  id: string;
  file_name: string;
  status: string;
  created_at: string;
}

interface Progress {
  status: string;
  progress: number;
  error?: string;
}

export const ResourceUpload: React.FC = () => {
  const [resources, setResources] = useState<Resource[]>([]);
  const [uploading, setUploading] = useState(false);
  const [progressMap, setProgressMap] = useState<Record<string, Progress>>({});

  // Fetch existing resources
  const fetchResources = async () => {
    try {
      const res = await fetch('http://localhost:8000/api/resources');
      const data = await res.json();
      setResources(data);
    } catch (err) {
      console.error('Failed to fetch resources:', err);
    }
  };

  useEffect(() => {
    fetchResources();
  }, []);

  const handleFileUpload = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;

    setUploading(true);
    const formData = new FormData();
    formData.append('file', file);

    try {
      // For now, we use a placeholder subject_id until Phase 4 (Graph UI) is ready
      // In a real flow, the user would select a subject first.
      const subject_id = '00000000-0000-0000-0000-000000000000'; 
      const res = await fetch(`http://localhost:8000/api/resources/upload?subject_id=${subject_id}`, {
        method: 'POST',
        body: formData,
      });
      const data = await res.json();
      
      if (data.id) {
        startProgressTracking(data.id);
        fetchResources();
      }
    } catch (err) {
      console.error('Upload failed:', err);
    } finally {
      setUploading(false);
    }
  };

  const startProgressTracking = (resourceId: string) => {
    const eventSource = new EventSource(`http://localhost:8000/api/resources/${resourceId}/progress`);
    
    eventSource.onmessage = (event) => {
      const data: Progress = JSON.parse(event.data);
      setProgressMap(prev => ({ ...prev, [resourceId]: data }));
      
      if (data.status === 'COMPLETED' || data.status === 'FAILED') {
        eventSource.close();
        fetchResources();
      }
    };

    eventSource.onerror = () => {
      eventSource.close();
    };
  };

  const deleteResource = async (id: string) => {
    try {
      await fetch(`http://localhost:8000/api/resources/${id}`, { method: 'DELETE' });
      fetchResources();
    } catch (err) {
      console.error('Delete failed:', err);
    }
  };

  return (
    <div className="resource-engine">
      <div className="upload-zone card">
        <h3>Upload Study Material</h3>
        <p className="subtitle">PDF textbooks, lecture notes, or past papers (Up to 1GB)</p>
        
        <label className="drop-area">
          <input type="file" accept=".pdf" onChange={handleFileUpload} disabled={uploading} hidden />
          {uploading ? (
            <div className="upload-status">
              <Loader2 className="animate-spin" />
              <span>Uploading and initiating pipeline...</span>
            </div>
          ) : (
            <div className="upload-prompt">
              <Upload size={40} />
              <span>Click or drag to upload PDF</span>
            </div>
          )}
        </label>
      </div>

      <div className="resource-list">
        <h3>My Resources</h3>
        <div className="grid">
          {resources.map(res => (
            <div key={res.id} className="card resource-card">
              <div className="resource-info">
                <FileText size={24} color="#4f46e5" />
                <div className="details">
                  <h4>{res.file_name}</h4>
                  <span className="timestamp">{new Date(res.created_at).toLocaleDateString()}</span>
                </div>
                <button className="btn-icon delete" onClick={() => deleteResource(res.id)}>
                  <Trash2 size={18} />
                </button>
              </div>

              <div className="processing-status">
                {progressMap[res.id] ? (
                  <div className="progress-container">
                    <div className="progress-bar">
                      <div 
                        className="progress-fill" 
                        style={{ width: `${progressMap[res.id].progress}%` }} 
                      />
                    </div>
                    <span className="status-text">
                      {progressMap[res.id].status} ({Math.round(progressMap[res.id].progress)}%)
                    </span>
                  </div>
                ) : (
                  <div className="final-status">
                    {res.status === 'READY' ? (
                      <span className="status-ready"><CheckCircle size={14} /> Ready for Search</span>
                    ) : res.status === 'FAILED' ? (
                      <span className="status-failed"><XCircle size={14} /> Processing Failed</span>
                    ) : (
                      <span className="status-pending"><Loader2 size={14} className="animate-spin" /> Initializing...</span>
                    )}
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
