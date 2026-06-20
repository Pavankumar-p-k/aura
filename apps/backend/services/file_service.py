import os
import hashlib
import shutil
from typing import Tuple
from config import settings

class FileService:
    @staticmethod
    def save_upload(file_data: bytes, original_filename: str) -> Tuple[str, str, int]:
        """
        Saves an uploaded file, returns (file_path, sha256, file_size).
        """
        sha256_hash = hashlib.sha256(file_data).hexdigest()
        file_size = len(file_data)
        
        # Create a unique filename based on hash but keep extension
        _, ext = os.path.splitext(original_filename)
        stored_filename = f"{sha256_hash}{ext}"
        file_path = os.path.join(settings.UPLOAD_DIR, stored_filename)
        
        # Save file to disk
        with open(file_path, "wb") as f:
            f.write(file_data)
            
        return file_path, sha256_hash, file_size

    @staticmethod
    def get_storage_path(filename: str) -> str:
        return os.path.join(settings.UPLOAD_DIR, filename)

    @staticmethod
    def delete_file(file_path: str):
        if os.path.exists(file_path):
            os.remove(file_path)
