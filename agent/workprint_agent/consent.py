"""Écran d'information et d'accord affiché au premier lancement (tkinter, stdlib)."""

from __future__ import annotations

from .config import Policy

TITLE_MODE_TEXT = {
    "full": "le titre complet des fenêtres (nom des documents, pages web…)",
    "redacted": "le titre des fenêtres, après effacement automatique des e-mails, numéros, montants et chemins",
    "none": "aucun titre de fenêtre (seulement le nom de l'application)",
}


def information_text(policy: Policy) -> str:
    collected = [
        "• l'application utilisée au premier plan et le temps passé dessus",
        f"• {TITLE_MODE_TEXT.get(policy.title_mode, TITLE_MODE_TEXT['redacted'])}",
        "• les périodes d'inactivité, de verrouillage et d'ouverture de session",
    ]
    if policy.collect_clipboard_events:
        collected.append("• le fait qu'une copie a eu lieu dans une application (jamais ce qui est copié)")
    if policy.collect_clicks:
        collected.append(
            "• l'élément d'interface sur lequel vous cliquez : son type (bouton, onglet, menu…) et, "
            "pour les boutons et menus uniquement, leur libellé (ex. « Valider ») — jamais le "
            "contenu d'un champ, d'une liste ou d'un document"
        )
    if policy.collect_network:
        collected.append("• les services en ligne et serveurs contactés par chaque application (noms de domaine)")

    never = (
        "Ne sont JAMAIS collectés : ce que vous tapez au clavier, le contenu du presse-papiers, "
        "le contenu de vos fichiers ou e-mails, des captures d'écran, l'historique de navigation "
        "privée, les mots de passe."
    )

    if policy.privacy_mode == "named":
        identity = (
            "Mode NOMINATIF : les données sont associées à votre nom. Elles servent à préparer "
            "les entretiens d'audit avec vous, jamais à évaluer votre performance."
        )
    else:
        identity = (
            "Mode PSEUDONYMISÉ : votre nom n'est pas transmis. Vous apparaissez sous un "
            "identifiant (ex. « Poste-07 ») rattaché à votre service."
        )

    period = ""
    if policy.audit_start or policy.audit_end:
        period = (
            f"\nPériode de l'audit : du {policy.audit_start or 'lancement'} "
            f"au {policy.audit_end or 'fin annoncée par votre employeur'}. "
            "La collecte s'arrête automatiquement à la fin de la période."
        )

    contact = f"\nContact : {policy.contact}" if policy.contact else ""

    return (
        f"{policy.org_name} réalise un audit de ses usages informatiques.\n"
        f"Finalité : {policy.purpose}.{period}\n\n"
        "Ce qui est mesuré sur ce poste :\n" + "\n".join(collected) + "\n\n"
        f"{never}\n\n{identity}\n\n"
        "Vous pouvez à tout moment mettre la collecte en pause ou retirer votre accord depuis "
        "l'icône Workprint près de l'horloge. Le retrait efface vos données du serveur."
        f"{contact}"
    )


def ask_consent(policy: Policy, current_department: str = "") -> tuple[bool, str]:
    """Affiche la fenêtre. Retourne (accepté, service choisi)."""
    import tkinter as tk
    from tkinter import ttk

    result = {"ok": False, "dept": current_department}
    root = tk.Tk()
    root.title(f"Workprint - audit des usages - {policy.org_name}")
    root.attributes("-topmost", True)
    root.resizable(False, False)
    root.protocol("WM_DELETE_WINDOW", root.destroy)

    frame = ttk.Frame(root, padding=18)
    frame.grid()
    ttk.Label(frame, text="Participation à l'audit des usages informatiques", font=("Segoe UI", 13, "bold")).grid(
        sticky="w", pady=(0, 10)
    )

    text = tk.Text(
        frame,
        width=86,
        height=22,
        wrap="word",
        font=("Segoe UI", 10),
        relief="flat",
        background=root.cget("background"),
    )
    text.insert("1.0", information_text(policy))
    text.configure(state="disabled")
    text.grid(sticky="we")

    dept_var = tk.StringVar(value=current_department)
    if policy.departments:
        row = ttk.Frame(frame)
        row.grid(sticky="w", pady=(12, 0))
        ttk.Label(row, text="Votre service : ").pack(side="left")
        combo = ttk.Combobox(row, textvariable=dept_var, values=policy.departments, state="readonly", width=30)
        combo.pack(side="left")

    buttons = ttk.Frame(frame)
    buttons.grid(sticky="e", pady=(16, 0))
    err = ttk.Label(frame, foreground="#b00020")
    err.grid(sticky="w")

    def accept():
        if policy.departments and not dept_var.get():
            err.configure(text="Merci de choisir votre service.")
            return
        result["ok"] = True
        result["dept"] = dept_var.get()
        root.destroy()

    ttk.Button(buttons, text="Je refuse", command=root.destroy).pack(side="left", padx=6)
    ttk.Button(buttons, text="J'accepte de participer", command=accept).pack(side="left")

    root.update_idletasks()
    w, h = root.winfo_width(), root.winfo_height()
    root.geometry(f"+{(root.winfo_screenwidth() - w) // 2}+{(root.winfo_screenheight() - h) // 3}")
    root.mainloop()
    return result["ok"], result["dept"]
