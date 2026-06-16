"""
email_automation.py
===================
Système d'envoi d'emails de prospection B2B
Compatible avec les fichiers CSV générés par scraper_leads_b2b.py
Bonnes pratiques anti-spam intégrées
"""

import pandas as pd
import smtplib
import time
import os
import random
import re
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
from datetime import datetime
from pathlib import Path


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# ⚙️  CONFIGURATION
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

SMTP_CONFIGS = {
    "gmail": {
        "server":   "smtp.gmail.com",
        "port":     587,
        "email":    "ainabruno56@gmail.com",
        "password": "hglr asrw azsl aqkg",   # ← App Password Gmail
        "nom":      "Aina Bruno",
    },
    # Ajouter d'autres comptes ici pour la rotation
    # "gmail2": { ... },
}

# ── Limites journalières recommandées ─────────────────────────────────────
# Gmail personnel   : 100-150 / jour max (au-delà → blocage)
# Gmail Workspace   : 500 / jour
# SendGrid/Brevo    : selon forfait
LIMITE_JOUR = 80          # Sécurité : rester sous la limite Gmail
DELAI_MIN   = 45          # secondes minimum entre deux envois
DELAI_MAX   = 90          # secondes maximum (variation aléatoire = naturel)
PAUSE_PAR_LOT = 300       # pause (sec) toutes les N emails (évite les pics)
TAILLE_LOT    = 20        # taille du lot avant pause

# ── Colonnes attendues dans le fichier CSV (scraper_leads_b2b.py) ──────────
COL_EMAIL       = "email_final"   # colonne prioritaire
COL_EMAIL_ALT   = "email"
COL_ENTREPRISE  = "nom_entreprise"
COL_VILLE       = "ville"
COL_SECTEUR     = "secteur_nom"
COL_SITE        = "site_web"
COL_TEL         = "telephone"
COL_STATUT      = "email_envoye"  # "NON" → à envoyer, "OUI" → déjà traité


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 📧 TEMPLATES D'EMAILS
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Conseil anti-spam :
# - Varier les objets (plusieurs versions ci-dessous)
# - Texte court, personnel, sans majuscules excessives
# - Pas de mots déclencheurs : "GRATUIT", "URGENT", "CLIQUEZ ICI", "Promotion"
# - Toujours inclure une façon de se désabonner (légal RGPD)

OBJETS = [
    "Une question rapide pour {entreprise}",
    "Idée pour développer {entreprise}",
    "Votre visibilité en ligne — {entreprise}",
    "Prise de contact — {entreprise}",
    "Pour {entreprise} : une suggestion",
]

# Template principal — court, humain, sans jargon commercial
TEMPLATE_CORPS = """Bonjour,

Je me permets de vous contacter au sujet de {entreprise}.

En recherchant des {secteur} dans votre région, j'ai constaté que vous n'aviez pas encore de site web visible en ligne — ou que votre présence numérique pourrait être renforcée.

C'est souvent le premier endroit où vos clients potentiels vous cherchent.

Je propose des solutions simples et abordables pour y remédier : site vitrine, refonte, ou amélioration du référencement local.

Si le sujet vous intéresse, je serais heureux d'en discuter 15 minutes par téléphone ou email, sans engagement.

Bonne journée,

{signature}

---
Vous ne souhaitez plus recevoir ce type de message ? Répondez simplement "désinscription"."""

SIGNATURE = """Aina Bruno — Développeur Web
Tél. : +261 34 66 568 86
Email : ainabruno56@gmail.com"""


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 🔧 FONCTIONS UTILITAIRES
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def valider_email(email: str) -> bool:
    """Vérifie basiquement qu'un email est valide."""
    if not email or pd.isna(email):
        return False
    pattern = r'^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$'
    return bool(re.match(pattern, str(email).strip()))


def nettoyer_secteur(secteur) -> str:
    """Transforme la valeur de secteur en texte lisible."""
    if not secteur or pd.isna(secteur):
        return "votre secteur"
    s = str(secteur).replace("_", " ").replace("[", "").replace("]", "").replace("'", "")
    # Garder les 3 premiers mots si c'est une liste
    mots = s.split(",")[0].strip().split()[:4]
    return " ".join(mots).lower() if mots else "votre secteur"


def choisir_objet(entreprise: str) -> str:
    """Choisit un objet aléatoirement parmi les variantes."""
    template = random.choice(OBJETS)
    return template.format(entreprise=entreprise)


def personnaliser_corps(row: dict) -> str:
    """Génère le corps de l'email personnalisé."""
    entreprise = str(row.get(COL_ENTREPRISE, "votre entreprise")).strip() or "votre entreprise"
    secteur    = nettoyer_secteur(row.get(COL_SECTEUR, ""))

    return TEMPLATE_CORPS.format(
        entreprise=entreprise,
        secteur=secteur,
        signature=SIGNATURE,
    )


def delai_aleatoire() -> int:
    """Retourne un délai aléatoire entre DELAI_MIN et DELAI_MAX."""
    return random.randint(DELAI_MIN, DELAI_MAX)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 📤 ENVOI SMTP
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def envoyer_email(
    destinataire: str,
    objet: str,
    corps: str,
    compte: str = "gmail",
    piece_jointe: str = None,
) -> tuple[bool, str]:
    """
    Envoie un email via SMTP.
    Retourne (succès: bool, message: str).
    """
    try:
        cfg = SMTP_CONFIGS[compte]

        msg = MIMEMultipart("alternative")
        msg["From"]    = f"{cfg['nom']} <{cfg['email']}>"
        msg["To"]      = destinataire
        msg["Subject"] = objet
        # En-têtes anti-spam recommandés
        msg["Reply-To"]          = cfg["email"]
        msg["X-Mailer"]          = "Python"
        msg["Precedence"]        = "bulk"
        msg["List-Unsubscribe"]  = f"<mailto:{cfg['email']}?subject=désinscription>"

        # Corps en texte brut (meilleur délivrabilité que HTML)
        msg.attach(MIMEText(corps, "plain", "utf-8"))

        # Pièce jointe optionnelle
        if piece_jointe and os.path.exists(piece_jointe):
            with open(piece_jointe, "rb") as f:
                part = MIMEBase("application", "octet-stream")
                part.set_payload(f.read())
                encoders.encode_base64(part)
                part.add_header(
                    "Content-Disposition",
                    f"attachment; filename={os.path.basename(piece_jointe)}",
                )
                msg.attach(part)

        with smtplib.SMTP(cfg["server"], cfg["port"], timeout=30) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(cfg["email"], cfg["password"])
            server.send_message(msg)

        return True, "OK"

    except smtplib.SMTPRecipientsRefused:
        return False, "Adresse email refusée"
    except smtplib.SMTPAuthenticationError:
        return False, "Erreur authentification SMTP — vérifier le mot de passe d'application"
    except smtplib.SMTPException as e:
        return False, f"Erreur SMTP : {e}"
    except Exception as e:
        return False, f"Erreur inattendue : {e}"


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 📊 CHARGEMENT & FILTRAGE DU FICHIER CSV
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def charger_prospects(fichier_csv: str) -> pd.DataFrame:
    """Charge et filtre les prospects depuis le CSV du scraper."""
    if not os.path.exists(fichier_csv):
        print(f"❌ Fichier introuvable : {fichier_csv}")
        return pd.DataFrame()

    df = pd.read_csv(fichier_csv, encoding="utf-8-sig")
    print(f"✅ {len(df)} lignes chargées depuis {fichier_csv}")

    # Ajouter colonne statut si absente
    if COL_STATUT not in df.columns:
        df[COL_STATUT] = "NON"

    # Résoudre la colonne email (email_final en priorité, sinon email)
    if COL_EMAIL not in df.columns:
        if COL_EMAIL_ALT in df.columns:
            df[COL_EMAIL] = df[COL_EMAIL_ALT]
        else:
            print("❌ Aucune colonne email trouvée dans le fichier.")
            return pd.DataFrame()

    # Filtrer : email valide + pas encore envoyé
    masque = (
        df[COL_EMAIL].apply(valider_email) &
        (df[COL_STATUT].astype(str).str.upper() != "OUI")
    )
    prospects = df[masque].copy()

    deja_traites = (df[COL_STATUT].astype(str).str.upper() == "OUI").sum()
    print(f"   Déjà traités    : {deja_traites}")
    print(f"   À traiter       : {len(prospects)}")
    print(f"   Email invalide  : {len(df) - len(prospects) - deja_traites}")

    return prospects


def sauvegarder_statuts(df_original: pd.DataFrame, fichier_csv: str):
    """Sauvegarde le fichier CSV avec les statuts mis à jour."""
    try:
        df_original.to_csv(fichier_csv, index=False, encoding="utf-8-sig")
        print(f"✅ Statuts sauvegardés dans {fichier_csv}")
    except Exception as e:
        print(f"❌ Impossible de sauvegarder : {e}")


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 🚀 ENVOI EN MASSE
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def envoyer_en_masse(
    fichier_csv: str,
    max_emails: int = 50,
    compte_smtp: str = "gmail",
    simulation: bool = True,
    piece_jointe: str = None,
):
    """
    Envoie des emails à tous les prospects non traités du fichier CSV.

    Paramètres
    ----------
    fichier_csv   : chemin vers le CSV généré par le scraper
    max_emails    : nombre maximum d'emails à envoyer cette session
    compte_smtp   : clé dans SMTP_CONFIGS
    simulation    : True = test sans envoi réel
    piece_jointe  : chemin vers un PDF/image à joindre (optionnel)
    """

    # ── Chargement ────────────────────────────────────────────────────────
    df_complet = pd.read_csv(fichier_csv, encoding="utf-8-sig")
    if COL_STATUT not in df_complet.columns:
        df_complet[COL_STATUT] = "NON"

    prospects = charger_prospects(fichier_csv)
    if prospects.empty:
        print("❌ Aucun prospect à traiter.")
        return

    max_emails = min(max_emails, LIMITE_JOUR, len(prospects))

    print(f"\n{'='*60}")
    print(f"  MODE : {'🧪 SIMULATION' if simulation else '🚀 ENVOI RÉEL'}")
    print(f"  Emails à traiter cette session : {max_emails}")
    if not simulation:
        print(f"  Délai entre envois : {DELAI_MIN}–{DELAI_MAX}s (aléatoire)")
        print(f"  Pause tous les {TAILLE_LOT} emails : {PAUSE_PAR_LOT}s")
    print(f"{'='*60}\n")

    if not simulation:
        confirm = input("⚠️  Confirmer l'envoi réel ? (oui/non) : ").strip().lower()
        if confirm != "oui":
            print("❌ Annulé.")
            return

    # ── Envoi ─────────────────────────────────────────────────────────────
    envoyes = 0
    echecs  = 0
    resultats = []

    lot = prospects.head(max_emails)

    for i, (idx_original, row) in enumerate(lot.iterrows(), 1):
        email      = str(row[COL_EMAIL]).strip()
        entreprise = str(row.get(COL_ENTREPRISE, "")).strip() or email

        objet = choisir_objet(entreprise)
        corps = personnaliser_corps(row)

        print(f"[{i:03d}/{max_emails}] {entreprise[:40]:<40} → {email}")

        if simulation:
            print(f"         ✓ Simulé | Objet : {objet[:55]}")
            statut = "OUI"
            envoyes += 1
        else:
            ok, msg = envoyer_email(
                destinataire=email,
                objet=objet,
                corps=corps,
                compte=compte_smtp,
                piece_jointe=piece_jointe,
            )
            if ok:
                print(f"         ✅ Envoyé")
                statut = "OUI"
                envoyes += 1
            else:
                print(f"         ❌ Échec — {msg}")
                statut = f"ERREUR: {msg}"
                echecs += 1

        # Mettre à jour le statut dans le DataFrame original
        df_complet.at[idx_original, COL_STATUT] = statut
        df_complet.at[idx_original, "date_envoi"] = datetime.now().strftime("%d/%m/%Y %H:%M")

        resultats.append({
            "email":      email,
            "entreprise": entreprise,
            "objet":      objet,
            "statut":     statut,
            "date":       datetime.now().strftime("%d/%m/%Y %H:%M"),
        })

        # ── Pauses anti-spam ──────────────────────────────────────────────
        if not simulation and i < max_emails:
            # Pause longue tous les N emails
            if i % TAILLE_LOT == 0:
                print(f"\n   ⏸️  Pause de {PAUSE_PAR_LOT}s après {TAILLE_LOT} emails...\n")
                time.sleep(PAUSE_PAR_LOT)
            else:
                delai = delai_aleatoire()
                print(f"         ⏳ Attente {delai}s...")
                time.sleep(delai)

    # ── Sauvegarde ────────────────────────────────────────────────────────
    sauvegarder_statuts(df_complet, fichier_csv)

    horodatage = datetime.now().strftime("%Y%m%d_%H%M")
    fichier_resultats = f"resultats_envoi_{horodatage}.csv"
    pd.DataFrame(resultats).to_csv(fichier_resultats, index=False, encoding="utf-8-sig")

    # ── Résumé ────────────────────────────────────────────────────────────
    print(f"\n{'='*60}")
    print(f"  RÉSUMÉ")
    print(f"{'='*60}")
    print(f"  ✅ Envoyés  : {envoyes}")
    print(f"  ❌ Échecs   : {echecs}")
    print(f"  📄 Résultats sauvegardés : {fichier_resultats}")
    print(f"{'='*60}")


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 📄 EXPORT APERÇU
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def exporter_apercu(fichier_csv: str, nb: int = 20, fichier_sortie: str = "apercu_emails.txt"):
    """Génère un fichier texte avec les N premiers emails personnalisés pour relecture."""
    prospects = charger_prospects(fichier_csv)
    if prospects.empty:
        return

    with open(fichier_sortie, "w", encoding="utf-8") as f:
        f.write(f"APERÇU DES EMAILS — généré le {datetime.now().strftime('%d/%m/%Y %H:%M')}\n")
        f.write(f"Fichier source : {fichier_csv}\n")
        f.write("=" * 70 + "\n\n")

        for i, (_, row) in enumerate(prospects.head(nb).iterrows(), 1):
            email      = str(row[COL_EMAIL]).strip()
            entreprise = str(row.get(COL_ENTREPRISE, "")).strip()
            objet      = choisir_objet(entreprise)
            corps      = personnaliser_corps(row)

            f.write(f"── EMAIL {i}/{nb} ──────────────────────────────────────────\n")
            f.write(f"À       : {email}\n")
            f.write(f"Objet   : {objet}\n")
            f.write("-" * 50 + "\n")
            f.write(corps)
            f.write("\n\n")

    print(f"✅ Aperçu exporté : {fichier_sortie}")


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 🖥️  PROGRAMME PRINCIPAL
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def main():
    print("\n" + "=" * 60)
    print("  📧 ENVOI EMAIL B2B — PROSPECTION EN MASSE")
    print("=" * 60)

    # ── Sélection du fichier CSV ───────────────────────────────────────────
    csvs = sorted(Path(".").glob("leads_*.csv"))
    if not csvs:
        fichier = input("\n📂 Chemin du fichier CSV : ").strip()
    elif len(csvs) == 1:
        fichier = str(csvs[0])
        print(f"\n📂 Fichier détecté : {fichier}")
    else:
        print("\n📂 Fichiers CSV disponibles :")
        for i, f in enumerate(csvs, 1):
            print(f"   [{i}] {f}")
        choix = input("▶️  Choisir (numéro) : ").strip()
        try:
            fichier = str(csvs[int(choix) - 1])
        except (ValueError, IndexError):
            print("❌ Choix invalide.")
            return

    # ── Menu ──────────────────────────────────────────────────────────────
    print("\n" + "=" * 60)
    print("  OPTIONS")
    print("=" * 60)
    print("  [1] 🧪 Simulation — prévisualiser sans envoyer")
    print("  [2] 📄 Exporter un aperçu des emails dans un fichier texte")
    print("  [3] 🚀 Envoi réel")
    print("=" * 60)
    choix = input("\n▶️  Votre choix (1/2/3) : ").strip()

    if choix == "1":
        nb = input(f"  Nombre d'emails à simuler : ").strip()
        envoyer_en_masse(
            fichier_csv=fichier,
            max_emails=int(nb) if nb.isdigit() else 10,
            simulation=True,
        )

    elif choix == "2":
        nb = input("  Nombre d'emails dans l'aperçu : ").strip()
        exporter_apercu(fichier, nb=int(nb) if nb.isdigit() else 20)

    elif choix == "3":
        nb    = input(f"  Nombre d'emails à envoyer (max {LIMITE_JOUR}/jour) : ").strip()
        envoyer_en_masse(
            fichier_csv=fichier,
            max_emails=int(nb) if nb.isdigit() else 30,
            simulation=False,
        )
    else:
        print("❌ Choix invalide.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n⚠️  Interrompu par l'utilisateur.")
    except Exception as e:
        import traceback
        print(f"\n❌ Erreur inattendue : {e}")
        traceback.print_exc()