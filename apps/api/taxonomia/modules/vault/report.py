"""Rapport scientifique PDF d'un dossier de l'Evidence Vault (reportlab, polices Vera embarquées).

Le rapport reprend uniquement le contenu enregistré dans le dossier. Tant qu'il n'a pas été relu par un
chercheur ou un taxonomiste autre que son créateur, ou si le contenu a changé depuis la relecture, chaque
page porte la mention « BROUILLON — non relu ».
"""

import io
import os
from datetime import UTC, datetime
from xml.sax.saxutils import escape

import reportlab
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

_FONTS = os.path.join(os.path.dirname(reportlab.__file__), "fonts")
_REGISTERED = False

OUTCOMES = {"soutient": "soutient", "contredit": "contredit", "neutre": "neutre"}
H_STATUS = {"ouverte": "Ouverte", "soutenue": "Soutenue", "refutee": "Réfutée", "non_concluante": "Non concluante"}


def _fonts() -> None:
    global _REGISTERED
    if _REGISTERED:
        return
    for name, file in (("Vera", "Vera.ttf"), ("Vera-Bold", "VeraBd.ttf"), ("Vera-Italic", "VeraIt.ttf"),
                       ("Vera-BoldItalic", "VeraBI.ttf")):
        pdfmetrics.registerFont(TTFont(name, os.path.join(_FONTS, file)))
    pdfmetrics.registerFontFamily("Vera", normal="Vera", bold="Vera-Bold", italic="Vera-Italic",
                                  boldItalic="Vera-BoldItalic")
    _REGISTERED = True


def _t(value) -> str:
    """Texte sûr pour Paragraph : échappé, et l'espace fine insécable absente de Vera remplacée."""
    return escape(str(value if value is not None else "—")).replace(" ", "\xa0")


def build_pdf(view: dict, state: dict) -> bytes:
    _fonts()
    base = ParagraphStyle("b", fontName="Vera", fontSize=9.5, leading=13.5, alignment=TA_LEFT)
    small = ParagraphStyle("s", parent=base, fontSize=8, leading=11, textColor=colors.HexColor("#4a5568"))
    h1 = ParagraphStyle("h1", parent=base, fontName="Vera-Bold", fontSize=16, leading=20, spaceAfter=4)
    h2 = ParagraphStyle("h2", parent=base, fontName="Vera-Bold", fontSize=11.5, leading=15, spaceBefore=10,
                        spaceAfter=4, textColor=colors.HexColor("#b33f0c"))
    h3 = ParagraphStyle("h3", parent=base, fontName="Vera-Bold", fontSize=10, leading=13, spaceBefore=6)
    P = lambda s, st=base: Paragraph(s, st)  # noqa: E731
    story = []

    story += [P(f"{_t(view['ref'])} · {_t(view['title'])}", h1),
              P(f"Dossier de preuves TAXONOMIA AI. Créé par {_t(view['created_by'])} le "
                f"{_t(view['created_at'][:10])}. Statut : {_t(view['status'])}. État du rapport : "
                f"{_t(state['label'])}.", small),
              P(f"Empreinte SHA-256 du contenu : {_t(state['hash'])}", small)]
    if view.get("summary"):
        story += [Spacer(1, 4), P(_t(view["summary"]))]
    if view.get("taxon"):
        story += [P(f"Taxon de rattachement : <i>{_t(view['taxon']['name'])}</i>")]

    story.append(P("Avertissement", h2))
    story.append(P("Ce rapport rassemble les preuves enregistrées dans le dossier. Les hypothèses qu'il contient "
                   "sont des pistes de recherche, pas des découvertes confirmées. Une identification n'est "
                   "établie que si elle a été validée par un taxonomiste ; une espèce nouvelle n'existe "
                   "qu'après description formelle publiée."))

    story.append(P("Observations", h2))
    if not view["observations"]:
        story.append(P("Aucune observation rattachée."))
    for o in view["observations"]:
        story.append(P(f"{_t(o['ref'])} · {_t(o['title'])}", h3))
        rows = [["Date", _t(o["observed_on"])],
                ["Position", f"{o['latitude']:.4f}, {o['longitude']:.4f}" if o["latitude"] is not None else "—"],
                ["Profondeur", f"{o['depth_m']} m" if o["depth_m"] is not None else "—"],
                ["Température / salinité",
                 f"{_t(o['temperature_c'])} °C / {_t(o['salinity_psu'])} PSU"],
                ["Statut", _t(o["status"])],
                ["Identification validée",
                 f"{_t(o['identified']['name'])} par {_t(o['identified']['by'])}" if o["identified"] else "aucune"]]
        if o["sequence"]:
            q = o["sequence"]["quality"]
            rows.append(["Séquence", f"{_t(o['sequence']['marker'])}, {o['sequence']['length']} pb, "
                                     f"bases ambiguës : {_t(q.get('ambiguous'))}"])
        story.append(_table(rows))
        if o["files"]:
            story.append(P("Fichiers originaux conservés (empreinte SHA-256) :", small))
            for f in o["files"]:
                story.append(P(f"{_t(f['name'])} — {_t(f['sha256'])}", small))
        if o["radar"]:
            r = o["radar"]
            story.append(P(f"Unknown Life Radar {_t(r['ref'])}, niveau {_t(r['level'])} : {_t(r['level_reason'])}",
                           small))

    story.append(P("Analyses", h2))
    if not view["analyses"]:
        story.append(P("Aucune analyse rattachée."))
    for a in view["analyses"]:
        story.append(P(f"{_t(a['label'])} · {_t(a['title'])} ({_t(a['status'])}, {_t((a['started_at'] or '')[:10])}, "
                       f"exécution {_t(a['run_id'][:8])}, code {_t(a['code_version'])})", h3))
        if a.get("verdict"):
            story.append(P(_t(a["verdict"])))
        for c in a.get("candidates") or []:
            story.append(P(f"• <i>{_t(c['name'])}</i> : {_t(c['level'])}"))
        for f in a.get("findings") or []:
            story.append(P(f"• {_t(f)}"))

    story.append(P("Hypothèses", h2))
    if not view["hypotheses"]:
        story.append(P("Aucune hypothèse enregistrée."))
    for h in view["hypotheses"]:
        story.append(P(f"{_t(h['ref'])} · {_t(h['statement'])} [{_t(H_STATUS.get(h['status'], h['status']))}]", h3))
        for label, key in (("Pour", "evidence_for"), ("Contre", "evidence_against"), ("Manquant", "missing"),
                           ("Analyses proposées", "analyses"), ("Protocole", "protocol")):
            if h[key]:
                story.append(P(f"<b>{label}</b>", small))
                story += [P(f"• {_t(x)}", small) for x in h[key]]
        for r in h["results"]:
            story.append(P(f"Résultat ({_t(OUTCOMES.get(r['outcome'], r['outcome']))}) enregistré par {_t(r['by'])} "
                           f"le {_t(r['at'][:10])} : {_t(r['text'])}"))
        if h["status_note"]:
            story.append(P(f"Décision : {_t(h['status_note'])}", small))

    story.append(P("Validations humaines", h2))
    story += [P(f"• {_t(v['type'])} {_t(v['subject'])} par {_t(v['by'])} : {_t(v['detail'])}")
              for v in view["validations"]] or [P("Aucune validation enregistrée.")]

    story.append(P("Chercheurs impliqués", h2))
    story.append(P(_t(", ".join(view["researchers"])) if view["researchers"] else "—"))

    story.append(P("Méthodes et références", h2))
    story.append(P("Distances génétiques : Kimura (1980), J. Mol. Evol. 16:111–120. Arbre : Neighbor-Joining, "
                   "Saitou & Nei (1987), Mol. Biol. Evol. 4:406–425. Écart de code-barres : Meyer & Paulay (2005), "
                   "PLoS Biol. 3:e422. Sources de données : WoRMS, OBIS, GBIF, NCBI GenBank, BOLD Systems, "
                   "FathomNet, telles que citées dans chaque analyse.", small))
    story += [P(f"• {_t(r['citation'])}" + (f" doi:{_t(r['doi'])}" if r["doi"] else "")
                + (f" {_t(r['url'])}" if r["url"] else "")) for r in view["references"]]

    story.append(P("Historique", h2))
    story += [P(f"{_t(e['at'][:16].replace('T', ' '))} · {_t(e['action'])} · {_t(e['by'])}", small)
              for e in view["history"]]

    buf = io.BytesIO()
    draft = not state["reviewed"]
    stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")

    def page(canvas, doc):
        canvas.saveState()
        canvas.setFont("Vera", 7.5)
        canvas.setFillColor(colors.HexColor("#4a5568"))
        canvas.drawString(18 * mm, 10 * mm, f"TAXONOMIA AI · {view['ref']} · généré le {stamp}")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"page {doc.page}")
        if draft:
            canvas.setFont("Vera-Bold", 38)
            canvas.setFillColor(colors.Color(0.85, 0.2, 0.1, alpha=0.13))
            canvas.translate(A4[0] / 2, A4[1] / 2)
            canvas.rotate(35)
            canvas.drawCentredString(0, 0, "BROUILLON — non relu")
        canvas.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=18 * mm,
                            bottomMargin=18 * mm, title=f"{view['ref']} {view['title']}", author="TAXONOMIA AI")
    doc.build(story, onFirstPage=page, onLaterPages=page)
    return buf.getvalue()


def _table(rows: list[list[str]]) -> Table:
    st = ParagraphStyle("c", fontName="Vera", fontSize=8.5, leading=11)
    t = Table([[Paragraph(_t(a), st), Paragraph(b if isinstance(b, str) else _t(b), st)] for a, b in rows],
              colWidths=[48 * mm, 122 * mm])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#cbd5e0")),
                           ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f1f4f8")),
                           ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return t
