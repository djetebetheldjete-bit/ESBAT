"""Dépôt et consultation des fichiers scientifiques originaux.

Stockage local en phase 1 (répertoire STORAGE_DIR, à placer sur un disque sauvegardé).
Seules les extensions scientifiques connues sont acceptées ; le contenu n'est jamais exécuté.
"""

import hashlib
import shutil
import tempfile
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from taxonomia.core.config import get_settings
from taxonomia.core.db import get_db
from taxonomia.core.deps import audit, get_current_user, require_roles
from taxonomia.modules.accounts.models import IMPORT_ROLES, User
from taxonomia.modules.files.models import StoredFile

router = APIRouter(prefix="/files", tags=["fichiers"])
uploaders = require_roles(*IMPORT_ROLES)

ALLOWED = {
    "image": {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".tif": "image/tiff",
              ".tiff": "image/tiff"},
    "video": {".mp4": "video/mp4", ".mov": "video/quicktime", ".mkv": "video/x-matroska"},
    "audio": {".wav": "audio/wav", ".flac": "audio/flac", ".mp3": "audio/mpeg"},
    "sequence": {".fasta": "text/plain", ".fa": "text/plain", ".fas": "text/plain", ".fastq": "text/plain",
                 ".gb": "text/plain", ".gbk": "text/plain", ".ab1": "application/octet-stream"},
    "document": {".pdf": "application/pdf", ".csv": "text/csv"},
}
_BY_EXT = {ext: (kind, mt) for kind, exts in ALLOWED.items() for ext, mt in exts.items()}


def _out(f: StoredFile, email: str | None = None) -> dict:
    return {"id": str(f.id), "sha256": f.sha256, "original_name": f.original_name, "kind": f.kind,
            "media_type": f.media_type, "size": f.size, "description": f.description, "created_at": f.created_at,
            "uploaded_by": email}


def store_upload(db: Session, file: UploadFile, description: str | None, uploaded_by: uuid.UUID | None,
                 kinds: tuple[str, ...] | None = None) -> StoredFile:
    """Conserve un fichier sous son empreinte SHA-256, en lecture seule. L'appelant valide la transaction."""
    s = get_settings()
    if not s.uploads_enabled:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Dépôt de fichiers désactivé sur la version de démonstration : elle n'a pas de stockage "
                            "permanent, et un fichier original ne doit jamais être perdu.")
    name = Path(file.filename or "fichier").name[:300]
    ext = Path(name).suffix.lower()
    if ext not in _BY_EXT or (kinds and _BY_EXT[ext][0] not in kinds):
        accepted = sorted(e for e, (k, _) in _BY_EXT.items() if not kinds or k in kinds)
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                            "Type de fichier non accepté. Formats : " + ", ".join(accepted))
    kind, media_type = _BY_EXT[ext]
    limit = s.max_upload_mb * 1024 * 1024
    root = Path(s.storage_dir)
    root.mkdir(parents=True, exist_ok=True)
    h, size = hashlib.sha256(), 0
    with tempfile.NamedTemporaryFile(dir=root, delete=False) as tmp:
        try:
            while chunk := file.file.read(1 << 20):
                size += len(chunk)
                if size > limit:
                    raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                                        f"Fichier trop volumineux (maximum {s.max_upload_mb} Mo)")
                h.update(chunk)
                tmp.write(chunk)
        except HTTPException:
            Path(tmp.name).unlink(missing_ok=True)
            raise
    if size == 0:
        Path(tmp.name).unlink(missing_ok=True)
        raise HTTPException(422, "Fichier vide")
    digest = h.hexdigest()
    key = f"{digest[:2]}/{digest}{ext}"
    dest = root / key
    if dest.exists():
        Path(tmp.name).unlink(missing_ok=True)  # contenu identique déjà conservé : l'original est intact
    else:
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(tmp.name, dest)
        dest.chmod(0o444)
    f = StoredFile(sha256=digest, original_name=name, kind=kind, media_type=media_type, size=size, storage_key=key,
                   description=(description or "").strip()[:2000] or None, uploaded_by=uploaded_by)
    db.add(f)
    db.flush()
    return f


@router.post("", status_code=status.HTTP_201_CREATED)
def upload(request: Request, file: UploadFile = File(...), description: str | None = Form(default=None),
           user: User = Depends(uploaders), db: Session = Depends(get_db)) -> dict:
    f = store_upload(db, file, description, user.id)
    audit(db, "file.upload", actor=user, target=f.original_name, request=request,
          details={"sha256": f.sha256, "size": f.size})
    db.commit()
    return _out(f, user.email)


@router.get("")
def list_files(_: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    rows = db.execute(select(StoredFile, User.email).outerjoin(User, User.id == StoredFile.uploaded_by)
                      .order_by(StoredFile.created_at.desc()).limit(200)).all()
    total = db.scalar(select(func.count(StoredFile.id))) or 0
    return {"items": [_out(f, e) for f, e in rows], "total": total}


@router.get("/{file_id}/download")
def download(file_id: uuid.UUID, _: User = Depends(get_current_user), db: Session = Depends(get_db)):
    f = db.get(StoredFile, file_id)
    if f is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fichier introuvable")
    path = Path(get_settings().storage_dir) / f.storage_key
    if not path.exists():
        raise HTTPException(status.HTTP_410_GONE, "Le fichier original est absent du stockage : à signaler")
    return FileResponse(path, media_type=f.media_type, filename=f.original_name,
                        headers={"X-Content-SHA256": f.sha256})
