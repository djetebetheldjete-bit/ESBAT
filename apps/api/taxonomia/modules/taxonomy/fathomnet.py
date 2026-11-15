"""Images de référence FathomNet (MBARI) pour un taxon, sans compte.

Points d'accès repris du client officiel fathomnet-py (licence MIT) :
  GET {api}/images/query/concept/{concept}        → liste d'images (url, uuid, profondeur, position, cadres)
  GET {api}/boundingboxes/query/count/{concept}   → {concept, count}
Les images sont affichées depuis FathomNet (pas de copie) avec leur lien ; chaque contributeur choisit
la licence de ses images : elle est consultable sur FathomNet. L'adresse e-mail des contributeurs,
présente dans les réponses, n'est jamais conservée ni affichée.
Ces images servent à la comparaison visuelle par un humain : aucune identification automatique.
"""

from urllib.parse import quote

from sqlalchemy.orm import Session

from taxonomia.core.config import get_settings
from taxonomia.modules.sources.http import get_json

MAX_IMAGES = 12


def reference_images(db: Session, concept: str) -> dict:
    api = get_settings().fathomnet_api.rstrip("/")
    count, _ = get_json(db, "fathomnet", f"{api}/boundingboxes/query/count/{quote(concept)}", missing_codes={404})
    body, meta = get_json(db, "fathomnet", f"{api}/images/query/concept/{quote(concept)}", missing_codes={404})
    images = []
    for img in (body if isinstance(body, list) else [])[:MAX_IMAGES]:
        if not isinstance(img, dict) or not img.get("url"):
            continue
        boxes = [{"x": b.get("x"), "y": b.get("y"), "width": b.get("width"), "height": b.get("height")}
                 for b in (img.get("boundingBoxes") or []) if isinstance(b, dict) and b.get("concept") == concept]
        images.append({"uuid": img.get("uuid"), "url": img["url"], "width": img.get("width"),
                       "height": img.get("height"), "depth_m": img.get("depthMeters"),
                       "latitude": img.get("latitude"), "longitude": img.get("longitude"),
                       "timestamp": img.get("timestamp"), "boxes": boxes})
    db.commit()
    return {"concept": concept, "annotations": (count or {}).get("count") if isinstance(count, dict) else None,
            "images": images, "source": "FathomNet (MBARI), https://database.fathomnet.org",
            "fetched_at": meta.fetched_at, "sha256": meta.sha256,
            "note": "Images de référence pour une comparaison visuelle par un humain. La licence de chaque image "
                    "est indiquée sur sa page FathomNet."}
