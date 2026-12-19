"""Rapport d'audit imprimable (HTML autonome, à enregistrer en PDF depuis le navigateur)."""

from __future__ import annotations

from datetime import datetime
from html import escape

from . import analytics


def _table(headers: list[str], rows: list[list], numeric: set[int] = frozenset()) -> str:
    head = "".join(f"<th{' class=n' if i in numeric else ''}>{escape(h)}</th>" for i, h in enumerate(headers))
    body = "".join(
        "<tr>"
        + "".join(f"<td{' class=n' if i in numeric else ''}>{escape(str(c))}</td>" for i, c in enumerate(r))
        + "</tr>"
        for r in rows
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body or '<tr><td>Aucune donnée</td></tr>'}</tbody></table>"


def render(ds: analytics.Dataset, policy: dict) -> str:
    ov = analytics.overview(ds)
    pats = analytics.patterns(ds)[:15]
    trans = analytics.transfers(ds)[:12]
    doms = [d for d in analytics.domains(ds) if d["category"] != analytics.UNCATEGORIZED][:20]
    procs = analytics.click_sequences(ds)[:12]
    proc_section = ""
    if procs:
        proc_section = (
            "<h2>Procédures répétées (suites de clics)</h2><p class=sub>Mêmes suites d'actions "
            "d'interface, répétées sur au moins deux jours.</p>"
            + _table(
                ["Procédure", "Occurrences", "Postes", "/ jour-poste", "Durée médiane (s)"],
                [
                    [" → ".join(p["steps"]), p["occurrences"], p["agents"], p["per_agent_day"], p["median_seconds"]]
                    for p in procs
                ],
                {1, 2, 3, 4},
            )
        )
    depts = analytics.departments(ds)
    period = ov["period"]

    kpis = [
        ("Postes observés", ov["agents_active"]),
        ("Jours-poste", ov["agent_days"]),
        ("Heures actives", ov["active_hours"]),
        ("h actives / jour / poste", ov["hours_per_agent_day"]),
        ("Outils et activités", ov["distinct_activities"]),
        ("Services SaaS", ov["distinct_saas"]),
        ("Changements d'outil / h", ov["switches_per_hour"]),
        ("Copies / jour / poste", ov["copies_per_agent_day"]),
    ]
    kpi_html = "".join(f"<div class=kpi><b>{escape(str(v))}</b><span>{escape(k)}</span></div>" for k, v in kpis)

    findings = []
    if pats:
        p = pats[0]
        findings.append(
            f"La séquence la plus coûteuse, <b>{escape(' → '.join(p['steps']))}</b>, se répète "
            f"{p['occurrences']} fois ({p['total_hours']} h cumulées, {p['per_agent_day']} fois par "
            f"jour et par poste concerné)."
        )
    rekey = [p for p in pats if p["manual_rekeying"]]
    if rekey:
        findings.append(
            f"{len(rekey)} séquences répétitives s'accompagnent de copier-coller : ce sont des "
            "candidates prioritaires à l'automatisation ou à l'intégration entre outils."
        )
    if trans:
        t = trans[0]
        findings.append(
            f"Le flux de copier-coller le plus fréquent va de <b>{escape(t['source'])}</b> vers "
            f"<b>{escape(t['target'])}</b> ({t['count']} transferts)."
        )
    if ov["switches_per_hour"] > 40:
        findings.append(
            f"Le rythme de {ov['switches_per_hour']} changements d'outil par heure indique une forte "
            "fragmentation du travail."
        )

    cats = _table(
        ["Catégorie", "Heures", "Part"],
        [[c["category"], c["hours"], f"{c['share']} %"] for c in ov["categories"]],
        {1, 2},
    )
    acts = _table(
        ["Outil / activité", "Catégorie", "Heures", "Part", "Postes", "min / jour-poste"],
        [
            [a["label"], a["category"], a["hours"], f"{a['share']} %", a["agents"], a["minutes_per_agent_day"]]
            for a in analytics.activities(ds)[:20]
        ],
        {2, 3, 4, 5},
    )
    pat_t = _table(
        [
            "Séquence",
            "Type",
            "Occurrences",
            "Postes",
            "/ jour-poste",
            "Durée médiane (min)",
            "Heures cumulées",
            "Copier-coller",
            "Score",
        ],
        [
            [
                " → ".join(p["steps"]),
                p["kind"],
                p["occurrences"],
                p["agents"],
                p["per_agent_day"],
                p["median_minutes"],
                p["total_hours"],
                "oui" if p["manual_rekeying"] else "-",
                p["automation_score"],
            ]
            for p in pats
        ],
        {2, 3, 4, 5, 6, 8},
    )
    trans_t = _table(
        ["Copié depuis", "Collé vers (probable)", "Transferts", "Postes", "/ jour-poste"],
        [[t["source"], t["target"], t["count"], t["agents"], t["per_agent_day"]] for t in trans],
        {2, 3, 4},
    )
    dom_t = _table(
        ["Service", "Catégorie", "Postes", "Jours", "Applications"],
        [[d["label"], d["category"], d["agents"], d["days"], ", ".join(d["apps"])] for d in doms],
        {2, 3},
    )
    dept_t = _table(
        ["Service", "Postes", "Heures", "Outils principaux"],
        [[d["department"], d["agents"], d["hours"], ", ".join(t["label"] for t in d["top"][:4])] for d in depts],
        {1, 2},
    )

    mode = "nominatif" if policy.get("privacy_mode") == "named" else "pseudonymisé"
    return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8">
<title>Rapport Workprint - {escape(policy.get("org_name", ""))}</title>
<style>
body{{font:14px/1.5 "Segoe UI",system-ui,sans-serif;color:#1f2937;max-width:1000px;margin:32px auto;padding:0 24px}}
h1{{font-size:26px;margin:0}} h2{{font-size:18px;margin:32px 0 8px;border-bottom:2px solid #6a4ce2;padding-bottom:4px}}
.brand{{display:flex;align-items:center;gap:8px;font-weight:600;color:#6a4ce2;margin-bottom:14px;font-size:13px;letter-spacing:.02em}}
.brand svg{{width:22px;height:22px}}
.sub{{color:#6b7280}} .kpis{{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:20px 0}}
.kpi{{border:1px solid #e5e7eb;border-radius:8px;padding:10px}} .kpi b{{display:block;font-size:22px}}
.kpi span{{color:#6b7280;font-size:12px}} table{{width:100%;border-collapse:collapse;font-size:13px}}
th,td{{text-align:left;padding:5px 8px;border-bottom:1px solid #e5e7eb}} th{{background:#f3f4f6}}
.n{{text-align:right;font-variant-numeric:tabular-nums}} ul.f li{{margin:6px 0}}
.note{{font-size:12px;color:#6b7280;margin-top:32px}}
@media print{{body{{margin:0}} h2{{break-after:avoid}} table{{break-inside:auto}}}}
</style></head><body>
<div class="brand"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 17v-2a8 8 0 0 1 16 0v1M8 18v-3a4 4 0 0 1 8 0v4M12 15v6"/></svg>WORKPRINT</div>
<h1>Cartographie des usages informatiques</h1>
<div class="sub">{escape(policy.get("org_name", ""))} · période observée : {escape(str(period["from"] or "-"))} → {escape(str(period["to"] or "-"))} · généré le {datetime.now():%d/%m/%Y %H:%M} · mode {mode}</div>
<div class="kpis">{kpi_html}</div>
<h2>Constats clés</h2><ul class="f">{"".join(f"<li>{f}</li>" for f in findings) or "<li>Pas encore assez de données.</li>"}</ul>
<h2>Répartition du temps par catégorie</h2>{cats}
<h2>Outils et activités</h2>{acts}
<h2>Tâches répétitives (candidates à l'automatisation)</h2>
<p class="sub">Séquences d'outils qui se répètent en moins de 15 minutes, sur au moins deux jours. Le score combine temps cumulé, régularité, présence de copier-coller et nombre de postes concernés.</p>{pat_t}
{proc_section}
<h2>Flux de copier-coller entre outils</h2>
<p class="sub">Une copie dans un outil suivie, dans les 2 minutes, du passage à un autre outil : indice de ressaisie manuelle.</p>{trans_t}
<h2>Services en ligne et serveurs utilisés</h2>{dom_t}
<h2>Par service</h2>{dept_t}
<p class="note">Données collectées avec l'information et l'accord des salariés. Aucune frappe clavier, aucun contenu de champ, de fichier ou de presse-papiers, aucune capture d'écran n'a été collecté. Les services de moins de {ds.min_group_size} personnes sont regroupés.</p>
</body></html>"""
