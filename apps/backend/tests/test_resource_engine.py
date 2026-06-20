import pytest
import os
import uuid
import io
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from main import app
from database import get_db
from models import Subject, Base

# Setup test database (sqlite for speed, but postgres is better for production)
# Since we are YOLO and production-grade, we'll use a test schema in the real DB
# or just assume the current DB is available for testing if isolated.
# For simplicity in this environment, we'll use the existing DB but cleanup.

client = TestClient(app)

@pytest.fixture
def test_db():
    from database import SessionLocal
    db = SessionLocal()
    # Create a test student and subject
    # This assumes tables exist
    yield db
    db.close()

@pytest.fixture
def test_subject(test_db):
    # Ensure a subject exists for testing
    subj_id = uuid.UUID('00000000-0000-0000-0000-000000000000')
    subj = test_db.query(Subject).filter(Subject.id == subj_id).first()
    if not subj:
        # We need a student first due to FK
        from models import Student
        student = Student(
            id=uuid.uuid4(),
            name="Test Student",
            email="test@aura.os",
            degree="Engineering",
            semester=1
        )
        test_db.add(student)
        test_db.commit()
        
        subj = Subject(
            id=subj_id,
            name="Test Subject",
            student_id=student.id
        )
        test_db.add(subj)
        test_db.commit()
    return subj

def test_upload_normal_pdf(test_subject):
    import random
    file_content = b"%PDF-1.4\n" + str(random.random()).encode()
    response = client.post(
        f"/api/resources/upload?subject_id={test_subject.id}",
        files={"file": (f"test_{random.randint(0,1000)}.pdf", io.BytesIO(file_content), "application/pdf")}
    )
    assert response.status_code == 200
    data = response.json()
    assert "id" in data
    assert data["status"] == "UPLOADED"

def test_upload_duplicate_file(test_subject):
    import random
    file_content = b"Duplicate Content " + str(random.random()).encode()
    # First upload
    client.post(
        f"/api/resources/upload?subject_id={test_subject.id}",
        files={"file": ("dup.pdf", io.BytesIO(file_content), "application/pdf")}
    )
    # Second upload
    response = client.post(
        f"/api/resources/upload?subject_id={test_subject.id}",
        files={"file": ("dup.pdf", io.BytesIO(file_content), "application/pdf")}
    )
    assert response.status_code == 200
    assert response.json()["status"] == "ALREADY_EXISTS"

def test_list_resources():
    response = client.get("/api/resources")
    assert response.status_code == 200
    assert isinstance(response.json(), list)

def test_delete_resource(test_subject):
    # Upload one to delete
    file_content = b"Delete Me"
    res = client.post(
        f"/api/resources/upload?subject_id={test_subject.id}",
        files={"file": ("delete.pdf", io.BytesIO(file_content), "application/pdf")}
    )
    resource_id = res.json()["id"]
    
    # Delete
    response = client.delete(f"/api/resources/{resource_id}")
    assert response.status_code == 200
    assert response.json()["status"] == "DELETED"
