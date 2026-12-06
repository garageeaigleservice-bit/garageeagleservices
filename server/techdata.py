"""Base de connaissances technique embarquée (fonctionne hors ligne).

- Causes de pannes, symptômes, mesures de référence et points de contrôle.
- Codes défaut OBD-II génériques (SAE J2012) avec description française.
- Décodage des numéros VIN (ISO 3779) et des numéros de châssis japonais (code modèle).

Les valeurs de mesure sont des repères d'atelier usuels : les données du constructeur priment.
"""
import re
from datetime import date

# --------------------------------------------------------------------------- #
#  Systèmes
# --------------------------------------------------------------------------- #
SYSTEMS = {
    "moteur": "Moteur & injection", "allumage": "Allumage & préchauffage", "suralim": "Admission & suralimentation",
    "echappement": "Échappement & dépollution", "refroid": "Refroidissement", "electrique": "Électricité & charge",
    "reseau": "Électronique & réseau", "freinage": "Freinage", "trains": "Suspension & direction", "pneus": "Pneumatiques",
    "transmission": "Transmission & embrayage", "clim": "Climatisation",
}

# --------------------------------------------------------------------------- #
#  Causes (id → libellé, système, catégorie de pièces, contrôles conseillés)
# --------------------------------------------------------------------------- #
C = lambda label, system, cat, checks: dict(label=label, system=system, category=cat, checks=checks)  # noqa: E731
CAUSES = {
    "batterie": C("Batterie usée ou déchargée", "electrique", "Électricité", ["Mesurer la tension au repos et au démarrage", "Test de capacité (testeur de batterie)", "Nettoyer et serrer les cosses"]),
    "cosses": C("Cosses oxydées / mauvaise masse", "electrique", "Électricité", ["Contrôler la chute de tension sur les câbles de masse", "Nettoyer les cosses et points de masse"]),
    "alternateur": C("Alternateur ou régulateur défaillant", "electrique", "Électricité", ["Mesurer la tension de charge (13,8–14,8 V)", "Tester les diodes / l'ondulation", "Vérifier la courroie et la tension"]),
    "courroie_acc": C("Courroie d'accessoires usée ou détendue", "electrique", "Distribution", ["Inspecter les fissures et le glazing", "Contrôler le tendeur et les galets"]),
    "demarreur": C("Démarreur / solénoïde défaillant", "electrique", "Électricité", ["Mesurer le courant d'appel", "Contrôler la commande + du solénoïde", "Vérifier le relais de démarrage"]),
    "parasite": C("Consommation parasite (décharge à l'arrêt)", "electrique", "Électricité", ["Mesurer le courant de fuite (< 50 mA après mise en veille)", "Isoler le circuit en retirant les fusibles un à un"]),
    "fusible_relais": C("Fusible, relais ou faisceau défectueux", "electrique", "Électricité", ["Contrôler fusibles et relais du circuit", "Rechercher les fils coupés ou oxydés"]),
    "ampoules": C("Ampoules ou feux défaillants", "electrique", "Électricité", ["Tester chaque ampoule", "Contrôler masse et connecteurs des optiques"]),
    "antidemarrage": C("Antidémarrage / clé non reconnue", "reseau", "Électricité", ["Lire les codes du module antidémarrage", "Essayer la clé de secours"]),
    "calculateur": C("Calculateur ou communication réseau (CAN)", "reseau", "Capteurs", ["Contrôler alimentations et masses du calculateur", "Mesurer la résistance du bus CAN (≈ 60 Ω)", "Vérifier les connecteurs"]),
    "capteur_vilo": C("Capteur de position vilebrequin", "moteur", "Capteurs", ["Contrôler le signal au démarrage (oscilloscope)", "Vérifier l'entrefer et la cible"]),
    "capteur_ac": C("Capteur d'arbre à cames / calage", "moteur", "Capteurs", ["Contrôler le signal du capteur", "Vérifier le calage de distribution"]),
    "distribution": C("Distribution (chaîne/courroie, calage, déphaseur)", "moteur", "Distribution", ["Contrôler le calage et l'état de la chaîne/courroie", "Vérifier l'électrovanne de déphasage et la qualité de l'huile"]),
    "maf": C("Débitmètre d'air encrassé ou défectueux", "suralim", "Capteurs", ["Comparer le débit d'air à la valeur théorique", "Nettoyer le capteur (produit adapté)", "Contrôler connecteur et alimentation"]),
    "prise_air": C("Prise d'air (durite, joint de collecteur)", "suralim", "Filtres", ["Test fumigène de l'admission", "Contrôler durites et colliers après le débitmètre"]),
    "filtre_air": C("Filtre à air colmaté", "suralim", "Filtres", ["Inspecter / remplacer le filtre à air"]),
    "papillon": C("Boîtier papillon encrassé ou capteur de position", "suralim", "Capteurs", ["Nettoyer le boîtier papillon", "Réapprentissage du ralenti", "Contrôler les capteurs de position (tension)"]),
    "map": C("Capteur de pression d'admission (MAP)", "suralim", "Capteurs", ["Comparer la pression lue à la pression atmosphérique moteur arrêté"]),
    "turbo": C("Turbo, durites de suralimentation ou électrovanne de pilotage", "suralim", "Injection", ["Test d'étanchéité du circuit de suralimentation", "Contrôler le jeu de l'axe de turbo", "Tester l'électrovanne / la géométrie variable"]),
    "egr": C("Vanne EGR encrassée ou bloquée", "echappement", "Capteurs", ["Contrôler l'ouverture/fermeture de la vanne EGR", "Nettoyer la vanne et le conduit"]),
    "catalyseur": C("Catalyseur inefficace ou obstrué", "echappement", "Échappement", ["Comparer les signaux des sondes amont/aval", "Mesurer la contre-pression d'échappement"]),
    "fap": C("Filtre à particules colmaté", "echappement", "Échappement", ["Lire la pression différentielle du FAP", "Lancer une régénération forcée", "Contrôler le capteur de pression différentielle"]),
    "sonde_o2": C("Sonde lambda (O2) ou son chauffage", "echappement", "Capteurs", ["Contrôler l'oscillation de la sonde amont", "Mesurer la résistance de chauffage"]),
    "evap": C("Système EVAP (bouchon, canister, électrovanne)", "echappement", "Entretien", ["Contrôler le joint du bouchon de réservoir", "Test fumigène du circuit EVAP"]),
    "bougies": C("Bougies d'allumage usées", "allumage", "Allumage", ["Inspecter l'électrode et l'écartement", "Remplacer selon l'intervalle constructeur"]),
    "bobines": C("Bobine d'allumage défaillante", "allumage", "Allumage", ["Permuter la bobine sur un autre cylindre et observer le raté", "Contrôler la commande primaire"]),
    "prechauffage": C("Bougies de préchauffage / relais (diesel)", "allumage", "Allumage", ["Mesurer la résistance de chaque bougie de préchauffage", "Contrôler le relais / boîtier de préchauffage"]),
    "injecteurs": C("Injecteurs encrassés, fuyards ou défectueux", "moteur", "Injection", ["Test de retour/débit des injecteurs (diesel)", "Équilibrage des injecteurs au diagnostic", "Contrôler la commande électrique"]),
    "pression_carb": C("Pression carburant insuffisante (pompe, régulateur, capteur)", "moteur", "Injection", ["Mesurer la pression de rampe / d'alimentation", "Contrôler le régulateur et le capteur de pression"]),
    "filtre_carb": C("Filtre à carburant colmaté / eau dans le gasoil", "moteur", "Filtres", ["Purger le décanteur d'eau", "Remplacer le filtre à carburant"]),
    "pompe_carb": C("Pompe à carburant / relais de pompe", "moteur", "Injection", ["Écouter l'amorçage de la pompe", "Mesurer débit et alimentation électrique"]),
    "carburant": C("Carburant de mauvaise qualité ou contaminé", "moteur", "Filtres", ["Prélever un échantillon de carburant", "Vidanger le réservoir si contaminé"]),
    "compression": C("Compression faible (segments, soupapes)", "moteur", "Distribution", ["Test de compression ou d'étanchéité cylindre par cylindre"]),
    "joint_culasse": C("Joint de culasse défaillant", "moteur", "Distribution", ["Test CO2 dans le vase d'expansion", "Contrôler la présence d'huile dans le liquide (et inversement)"]),
    "segments": C("Segments / joints de queues de soupapes usés", "moteur", "Distribution", ["Mesurer la consommation d'huile", "Test de compression sèche puis humide"]),
    "huile": C("Niveau d'huile bas ou huile dégradée", "moteur", "Lubrifiants", ["Contrôler le niveau et l'état de l'huile", "Vidange et remplacement du filtre à huile"]),
    "pompe_huile": C("Pression d'huile insuffisante (pompe, crépine, coussinets)", "moteur", "Lubrifiants", ["Mesurer la pression d'huile au manomètre", "Contrôler le manocontact"]),
    "fuite_huile": C("Fuite d'huile (joints, carter)", "moteur", "Lubrifiants", ["Nettoyer et localiser la fuite (traceur UV)"]),
    "capteur_temp": C("Capteur de température moteur", "refroid", "Capteurs", ["Comparer la température lue à la température réelle (thermomètre IR)"]),
    "thermostat": C("Thermostat bloqué", "refroid", "Refroidissement", ["Contrôler la montée en température et l'ouverture du thermostat"]),
    "liquide_refr": C("Niveau de liquide de refroidissement bas / fuite", "refroid", "Refroidissement", ["Test de pression du circuit de refroidissement", "Contrôler durites, colliers et radiateur"]),
    "pompe_eau": C("Pompe à eau défaillante", "refroid", "Refroidissement", ["Rechercher une fuite au trou témoin", "Contrôler le jeu de l'axe"]),
    "ventilateur": C("Ventilateur de refroidissement / relais / visco-coupleur", "refroid", "Refroidissement", ["Contrôler l'enclenchement du ventilateur", "Tester le relais et le visco-coupleur"]),
    "radiateur": C("Radiateur colmaté", "refroid", "Refroidissement", ["Contrôler la différence de température entrée/sortie", "Nettoyer les ailettes"]),
    "plaquettes": C("Plaquettes de frein usées", "freinage", "Freinage", ["Mesurer l'épaisseur des garnitures (mini 3 mm)"]),
    "disques": C("Disques de frein usés ou voilés", "freinage", "Freinage", ["Mesurer l'épaisseur et le voile des disques"]),
    "etriers": C("Étrier grippé / flexible obstrué", "freinage", "Freinage", ["Contrôler le coulissement de l'étrier", "Comparer la température des roues après essai"]),
    "liquide_frein": C("Liquide de frein usé, fuite ou air dans le circuit", "freinage", "Freinage", ["Mesurer le taux d'humidité du liquide", "Purger le circuit", "Rechercher les fuites"]),
    "maitre_cyl": C("Maître-cylindre ou servofrein défaillant", "freinage", "Freinage", ["Test de maintien de la pédale", "Contrôler la dépression du servofrein"]),
    "capteur_abs": C("Capteur de vitesse de roue (ABS) ou cible", "freinage", "Capteurs", ["Lire les vitesses de roue en données live", "Contrôler la cible et l'entrefer"]),
    "amortisseurs": C("Amortisseurs usés", "trains", "Suspension", ["Test de rebond / banc", "Rechercher les fuites d'huile"]),
    "rotules": C("Rotules, biellettes ou silentblocs usés", "trains", "Suspension", ["Contrôler les jeux au levier", "Inspecter les soufflets et silentblocs"]),
    "parallelisme": C("Géométrie / parallélisme déréglé", "trains", "Pneumatiques", ["Contrôler la géométrie sur banc"]),
    "equilibrage": C("Roues déséquilibrées ou jantes voilées", "pneus", "Pneumatiques", ["Équilibrer les roues", "Contrôler le voile des jantes"]),
    "pneus": C("Pneus usés, déformés ou mal gonflés", "pneus", "Pneumatiques", ["Mesurer la profondeur de sculpture", "Contrôler la pression à froid", "Rechercher hernies et usure irrégulière"]),
    "direction_ass": C("Direction assistée (liquide, pompe, crémaillère)", "trains", "Direction", ["Contrôler le niveau et l'état du liquide", "Rechercher les fuites", "Vérifier la courroie de pompe"]),
    "embrayage": C("Embrayage usé (disque, mécanisme, butée)", "transmission", "Embrayage", ["Test de patinage en charge", "Contrôler la garde de la pédale"]),
    "hydraulique_emb": C("Commande d'embrayage hydraulique (émetteur/récepteur)", "transmission", "Embrayage", ["Purger la commande", "Rechercher les fuites"]),
    "huile_bv": C("Niveau / qualité d'huile de boîte ou de pont", "transmission", "Lubrifiants", ["Contrôler le niveau d'huile de boîte, de pont et de transfert"]),
    "cardans": C("Cardans, soufflets ou roulements", "transmission", "Transmission", ["Inspecter les soufflets", "Essai en braquage pour les claquements"]),
    "bva": C("Boîte automatique (ATF, électrovannes, capteurs)", "transmission", "Transmission", ["Contrôler niveau et état de l'ATF", "Lire les codes du calculateur de boîte", "Contrôler les électrovannes"]),
    "clim_gaz": C("Charge de gaz insuffisante / fuite de climatisation", "clim", "Climatisation", ["Mesurer les pressions haute/basse", "Recherche de fuite (traceur)", "Recharger selon la quantité constructeur"]),
    "compresseur": C("Compresseur ou embrayage de compresseur", "clim", "Climatisation", ["Contrôler l'enclenchement de l'embrayage", "Mesurer les pressions"]),
    "condenseur": C("Condenseur encrassé / ventilateur", "clim", "Climatisation", ["Nettoyer le condenseur", "Vérifier le ventilateur"]),
    "filtre_hab": C("Filtre d'habitacle colmaté", "clim", "Filtres", ["Remplacer le filtre d'habitacle"]),
    "capteur_vitesse": C("Capteur de vitesse véhicule / de boîte", "transmission", "Capteurs", ["Comparer la vitesse lue au compteur et au GPS", "Contrôler le capteur et son connecteur"]),
}

# --------------------------------------------------------------------------- #
#  Codes défaut OBD-II génériques (code → description, système, gravité, causes)
# --------------------------------------------------------------------------- #
H, M, L = "élevée", "moyenne", "faible"
_D = {
    "P0010": ("Actionneur de calage d'arbre à cames A (rangée 1) — circuit", "moteur", M, ["distribution", "huile", "calculateur"]),
    "P0011": ("Calage d'arbre à cames A trop avancé / performances (rangée 1)", "moteur", M, ["huile", "distribution"]),
    "P0016": ("Corrélation vilebrequin / arbre à cames (rangée 1, capteur A)", "moteur", H, ["distribution", "capteur_ac", "capteur_vilo"]),
    "P0030": ("Chauffage de sonde O2 (rangée 1, sonde 1) — circuit", "echappement", L, ["sonde_o2", "fusible_relais"]),
    "P0087": ("Pression de rampe carburant trop basse", "moteur", H, ["filtre_carb", "pression_carb", "pompe_carb", "carburant"]),
    "P0088": ("Pression de rampe carburant trop élevée", "moteur", H, ["pression_carb"]),
    "P0093": ("Fuite importante détectée dans le circuit carburant", "moteur", H, ["pression_carb", "injecteurs"]),
    "P0100": ("Débitmètre d'air (MAF) — circuit", "suralim", M, ["maf", "fusible_relais"]),
    "P0101": ("Débitmètre d'air — plage / performances", "suralim", M, ["maf", "prise_air", "filtre_air"]),
    "P0102": ("Débitmètre d'air — signal trop faible", "suralim", M, ["maf", "fusible_relais"]),
    "P0103": ("Débitmètre d'air — signal trop élevé", "suralim", M, ["maf", "fusible_relais"]),
    "P0106": ("Capteur de pression d'admission (MAP) — plage / performances", "suralim", M, ["map", "prise_air"]),
    "P0107": ("Capteur de pression d'admission (MAP) — signal trop faible", "suralim", M, ["map", "fusible_relais"]),
    "P0108": ("Capteur de pression d'admission (MAP) — signal trop élevé", "suralim", M, ["map", "fusible_relais"]),
    "P0110": ("Capteur de température d'air d'admission — circuit", "suralim", L, ["maf", "fusible_relais"]),
    "P0112": ("Capteur de température d'air d'admission — signal trop faible", "suralim", L, ["maf", "fusible_relais"]),
    "P0113": ("Capteur de température d'air d'admission — signal trop élevé", "suralim", L, ["maf", "fusible_relais"]),
    "P0115": ("Capteur de température du liquide de refroidissement — circuit", "refroid", M, ["capteur_temp"]),
    "P0116": ("Capteur de température du liquide — plage / performances", "refroid", M, ["capteur_temp", "thermostat"]),
    "P0117": ("Capteur de température du liquide — signal trop faible", "refroid", M, ["capteur_temp"]),
    "P0118": ("Capteur de température du liquide — signal trop élevé", "refroid", M, ["capteur_temp", "fusible_relais"]),
    "P0120": ("Capteur de position papillon / pédale A — circuit", "suralim", M, ["papillon"]),
    "P0121": ("Capteur de position papillon A — plage / performances", "suralim", M, ["papillon"]),
    "P0122": ("Capteur de position papillon A — signal trop faible", "suralim", M, ["papillon", "fusible_relais"]),
    "P0123": ("Capteur de position papillon A — signal trop élevé", "suralim", M, ["papillon", "fusible_relais"]),
    "P0128": ("Thermostat — température du liquide sous le seuil de régulation", "refroid", L, ["thermostat", "capteur_temp"]),
    "P0130": ("Sonde O2 (rangée 1, sonde 1) — circuit", "echappement", M, ["sonde_o2"]),
    "P0131": ("Sonde O2 (rangée 1, sonde 1) — tension basse", "echappement", M, ["sonde_o2", "prise_air"]),
    "P0132": ("Sonde O2 (rangée 1, sonde 1) — tension élevée", "echappement", M, ["sonde_o2"]),
    "P0133": ("Sonde O2 (rangée 1, sonde 1) — réponse lente", "echappement", M, ["sonde_o2"]),
    "P0134": ("Sonde O2 (rangée 1, sonde 1) — aucune activité", "echappement", M, ["sonde_o2", "fusible_relais"]),
    "P0135": ("Chauffage de sonde O2 (rangée 1, sonde 1) — circuit", "echappement", L, ["sonde_o2", "fusible_relais"]),
    "P0136": ("Sonde O2 (rangée 1, sonde 2) — circuit", "echappement", L, ["sonde_o2"]),
    "P0141": ("Chauffage de sonde O2 (rangée 1, sonde 2) — circuit", "echappement", L, ["sonde_o2", "fusible_relais"]),
    "P0171": ("Mélange trop pauvre (rangée 1)", "moteur", M, ["prise_air", "maf", "pression_carb", "filtre_carb", "injecteurs"]),
    "P0172": ("Mélange trop riche (rangée 1)", "moteur", M, ["injecteurs", "maf", "sonde_o2", "filtre_air"]),
    "P0174": ("Mélange trop pauvre (rangée 2)", "moteur", M, ["prise_air", "maf", "pression_carb"]),
    "P0175": ("Mélange trop riche (rangée 2)", "moteur", M, ["injecteurs", "maf", "sonde_o2"]),
    "P0190": ("Capteur de pression de rampe carburant — circuit", "moteur", M, ["pression_carb", "fusible_relais"]),
    "P0191": ("Capteur de pression de rampe carburant — plage / performances", "moteur", M, ["pression_carb", "filtre_carb"]),
    "P0192": ("Capteur de pression de rampe carburant — signal trop faible", "moteur", M, ["pression_carb", "fusible_relais"]),
    "P0193": ("Capteur de pression de rampe carburant — signal trop élevé", "moteur", M, ["pression_carb", "fusible_relais"]),
    "P0200": ("Circuit d'injecteur", "moteur", M, ["injecteurs", "fusible_relais"]),
    "P0217": ("Surchauffe moteur", "refroid", H, ["liquide_refr", "thermostat", "ventilateur", "pompe_eau", "radiateur", "joint_culasse"]),
    "P0219": ("Survitesse moteur", "moteur", H, ["calculateur"]),
    "P0230": ("Pompe à carburant — circuit primaire", "moteur", H, ["pompe_carb", "fusible_relais"]),
    "P0234": ("Suralimentation excessive (overboost)", "suralim", H, ["turbo", "map"]),
    "P0235": ("Capteur de pression de suralimentation A — circuit", "suralim", M, ["map", "fusible_relais"]),
    "P0299": ("Sous-alimentation du turbo", "suralim", M, ["turbo", "prise_air", "filtre_air", "egr"]),
    "P0300": ("Ratés d'allumage aléatoires / multiples détectés", "allumage", H, ["bougies", "bobines", "injecteurs", "prise_air", "compression", "carburant"]),
    "P0325": ("Capteur de cliquetis 1 (rangée 1) — circuit", "allumage", L, ["fusible_relais", "carburant"]),
    "P0335": ("Capteur de position vilebrequin A — circuit", "moteur", H, ["capteur_vilo", "fusible_relais"]),
    "P0336": ("Capteur de position vilebrequin A — plage / performances", "moteur", H, ["capteur_vilo", "distribution"]),
    "P0340": ("Capteur de position d'arbre à cames A (rangée 1) — circuit", "moteur", M, ["capteur_ac", "fusible_relais"]),
    "P0380": ("Bougies de préchauffage, circuit A", "allumage", M, ["prechauffage", "fusible_relais"]),
    "P0400": ("Recirculation des gaz d'échappement (EGR) — débit", "echappement", M, ["egr"]),
    "P0401": ("EGR — débit insuffisant", "echappement", M, ["egr"]),
    "P0402": ("EGR — débit excessif", "echappement", M, ["egr"]),
    "P0403": ("EGR — circuit de commande", "echappement", M, ["egr", "fusible_relais"]),
    "P0404": ("EGR — plage / performances", "echappement", M, ["egr"]),
    "P0420": ("Efficacité du catalyseur sous le seuil (rangée 1)", "echappement", M, ["catalyseur", "sonde_o2", "bougies"]),
    "P0430": ("Efficacité du catalyseur sous le seuil (rangée 2)", "echappement", M, ["catalyseur", "sonde_o2"]),
    "P0440": ("Système EVAP — dysfonctionnement", "echappement", L, ["evap"]),
    "P0442": ("Système EVAP — petite fuite détectée", "echappement", L, ["evap"]),
    "P0446": ("Système EVAP — commande de mise à l'air", "echappement", L, ["evap"]),
    "P0455": ("Système EVAP — fuite importante détectée", "echappement", L, ["evap"]),
    "P0480": ("Commande du ventilateur de refroidissement 1 — circuit", "refroid", M, ["ventilateur", "fusible_relais"]),
    "P0500": ("Capteur de vitesse du véhicule A", "transmission", M, ["capteur_vitesse"]),
    "P0505": ("Système de régulation du ralenti", "suralim", M, ["papillon", "prise_air"]),
    "P0506": ("Régime de ralenti inférieur à la consigne", "suralim", L, ["papillon", "prise_air"]),
    "P0507": ("Régime de ralenti supérieur à la consigne", "suralim", L, ["papillon", "prise_air"]),
    "P0560": ("Tension du système", "electrique", M, ["batterie", "alternateur", "cosses"]),
    "P0562": ("Tension du système trop basse", "electrique", M, ["batterie", "alternateur", "cosses"]),
    "P0563": ("Tension du système trop élevée", "electrique", M, ["alternateur"]),
    "P0600": ("Liaison de communication série", "reseau", M, ["calculateur"]),
    "P0601": ("Calculateur — erreur de mémoire (somme de contrôle)", "reseau", H, ["calculateur"]),
    "P0606": ("Calculateur — processeur", "reseau", H, ["calculateur", "batterie"]),
    "P0627": ("Commande de pompe à carburant — circuit ouvert", "moteur", H, ["pompe_carb", "fusible_relais"]),
    "P0700": ("Système de commande de transmission (défaut dans le calculateur de boîte)", "transmission", M, ["bva"]),
    "P0705": ("Capteur de gamme de transmission — circuit", "transmission", M, ["bva"]),
    "P0715": ("Capteur de vitesse d'entrée / turbine — circuit", "transmission", M, ["bva", "capteur_vitesse"]),
    "P0720": ("Capteur de vitesse de sortie — circuit", "transmission", M, ["bva", "capteur_vitesse"]),
    "P0730": ("Rapport de démultiplication incorrect", "transmission", H, ["bva", "huile_bv"]),
    "P0740": ("Embrayage de convertisseur de couple — circuit", "transmission", M, ["bva"]),
    "P0741": ("Embrayage de convertisseur — performances ou bloqué ouvert", "transmission", M, ["bva", "huile_bv"]),
    "P0750": ("Électrovanne de passage A", "transmission", M, ["bva"]),
    "P2002": ("Efficacité du filtre à particules sous le seuil (rangée 1)", "echappement", M, ["fap"]),
    "P2135": ("Corrélation des tensions des capteurs papillon / pédale A/B", "suralim", H, ["papillon", "fusible_relais"]),
    "P2263": ("Système de suralimentation turbo — performances", "suralim", M, ["turbo", "prise_air", "egr"]),
    "P242F": ("Restriction du filtre à particules — accumulation de cendres", "echappement", M, ["fap"]),
    "P2463": ("Filtre à particules — accumulation de suies", "echappement", M, ["fap", "injecteurs", "egr"]),
    "U0100": ("Perte de communication avec le calculateur moteur (ECM/PCM A)", "reseau", H, ["calculateur", "batterie"]),
    "U0101": ("Perte de communication avec le calculateur de boîte (TCM)", "reseau", M, ["calculateur"]),
    "U0121": ("Perte de communication avec le module ABS", "reseau", M, ["calculateur", "capteur_abs"]),
    "U0140": ("Perte de communication avec le boîtier de servitude (BCM)", "reseau", M, ["calculateur"]),
    "U0155": ("Perte de communication avec le combiné d'instruments", "reseau", L, ["calculateur"]),
    "C0035": ("Capteur de vitesse de roue avant gauche — circuit", "freinage", M, ["capteur_abs", "fusible_relais"]),
    "C0040": ("Capteur de vitesse de roue avant droite — circuit", "freinage", M, ["capteur_abs", "fusible_relais"]),
    "C0045": ("Capteur de vitesse de roue arrière gauche — circuit", "freinage", M, ["capteur_abs", "fusible_relais"]),
    "C0050": ("Capteur de vitesse de roue arrière droite — circuit", "freinage", M, ["capteur_abs", "fusible_relais"]),
}
for _n in range(1, 13):
    _D[f"P03{_n:02d}"] = (f"Raté d'allumage détecté — cylindre {_n}", "allumage", H, ["bougies", "bobines", "injecteurs", "compression"])
for _n in range(1, 9):
    _D[f"P020{_n}"] = (f"Circuit de l'injecteur — cylindre {_n}", "moteur", M, ["injecteurs", "fusible_relais"])
for _n, _l in zip(range(1, 9), "ABCDEFGH"):
    _D[f"P035{_n}"] = (f"Bobine d'allumage {_l} — circuit primaire / secondaire", "allumage", M, ["bobines", "fusible_relais"])

DTC = {k: dict(code=k, description=v[0], system=v[1], severity=v[2], causes=v[3]) for k, v in _D.items()}

_P_FAMILY = {"0": "Dosage air / carburant et commandes auxiliaires d'émission", "1": "Dosage air / carburant",
             "2": "Dosage air / carburant (circuit d'injecteurs)", "3": "Allumage ou ratés", "4": "Contrôles auxiliaires d'émission",
             "5": "Vitesse, ralenti et entrées auxiliaires", "6": "Calculateur et sorties auxiliaires", "7": "Transmission",
             "8": "Transmission", "9": "Transmission", "A": "Propulsion hybride", "B": "Propulsion hybride", "C": "Propulsion hybride"}
_P_SYS = {"0": "moteur", "1": "moteur", "2": "moteur", "3": "allumage", "4": "echappement", "5": "suralim", "6": "reseau",
          "7": "transmission", "8": "transmission", "9": "transmission", "A": "electrique", "B": "electrique", "C": "electrique"}
DTC_RE = re.compile(r"^[PBCU][0-3][0-9A-F]{3}$")


def lookup_dtc(code):
    """Description d'un code : base embarquée, sinon interprétation de sa structure SAE J2012."""
    code = (code or "").strip().upper()
    if code in DTC:
        return dict(DTC[code], known=True)
    if not DTC_RE.match(code):
        return None
    letter, d1, d2 = code[0], code[1], code[2]
    domain = {"P": "Groupe motopropulseur", "B": "Carrosserie", "C": "Châssis", "U": "Réseau de communication"}[letter]
    specific = d1 in "13" or (letter == "U" and d1 in "13")
    origin = "spécifique au constructeur" if specific else "générique (SAE)"
    family = _P_FAMILY.get(d2, "") if letter == "P" else ""
    system = {"P": _P_SYS.get(d2, "moteur"), "B": "electrique", "C": "freinage", "U": "reseau"}[letter]
    desc = f"{domain} — code {origin}" + (f" : {family}" if family else "")
    return dict(code=code, description=desc, system=system, severity=M, causes=[], known=False,
                note="Code absent de la base embarquée : consultez la documentation du constructeur pour le libellé exact.")


# --------------------------------------------------------------------------- #
#  Symptômes (id → libellé, système, causes pondérées)
# --------------------------------------------------------------------------- #
S = lambda label, system, causes, critical=False: dict(label=label, system=system, causes=causes, critical=critical)  # noqa: E731
SYMPTOMS = {
    "voyant_moteur": S("Voyant moteur allumé", "moteur", {"capteur_temp": 1, "sonde_o2": 1, "maf": 1}),
    "voyant_moteur_clignote": S("Voyant moteur clignotant", "allumage", {"bougies": 3, "bobines": 3, "injecteurs": 2}, True),
    "ne_demarre_pas": S("Le moteur ne démarre pas", "electrique", {"batterie": 3, "demarreur": 3, "capteur_vilo": 2, "pompe_carb": 2, "antidemarrage": 1, "fusible_relais": 2, "filtre_carb": 1}),
    "demarrage_difficile": S("Démarrage difficile", "moteur", {"batterie": 2, "prechauffage": 2, "filtre_carb": 2, "pression_carb": 2, "capteur_vilo": 1, "injecteurs": 1, "compression": 1}),
    "perte_puissance": S("Perte de puissance", "suralim", {"turbo": 3, "filtre_air": 2, "filtre_carb": 2, "injecteurs": 2, "egr": 2, "fap": 2, "catalyseur": 1, "prise_air": 1}),
    "ralenti_instable": S("Ralenti instable / calage", "suralim", {"prise_air": 3, "papillon": 3, "bougies": 2, "maf": 2, "egr": 2, "injecteurs": 1}),
    "rates": S("Ratés, à-coups à l'accélération", "allumage", {"bougies": 3, "bobines": 3, "injecteurs": 2, "filtre_carb": 1, "compression": 1}),
    "fumee_noire": S("Fumée noire", "moteur", {"injecteurs": 3, "filtre_air": 3, "turbo": 2, "egr": 2, "maf": 1}),
    "fumee_bleue": S("Fumée bleue (consommation d'huile)", "moteur", {"segments": 3, "turbo": 3, "huile": 1}),
    "fumee_blanche": S("Fumée blanche persistante", "moteur", {"joint_culasse": 3, "injecteurs": 2, "prechauffage": 1}, True),
    "surconsommation": S("Consommation de carburant excessive", "moteur", {"injecteurs": 2, "sonde_o2": 2, "filtre_air": 2, "capteur_temp": 2, "thermostat": 1, "pneus": 1, "etriers": 1}),
    "bruit_moteur": S("Bruit / cliquetis moteur", "moteur", {"huile": 3, "distribution": 2, "pompe_huile": 2, "carburant": 1}),
    "voyant_huile": S("Voyant de pression d'huile allumé", "moteur", {"huile": 3, "pompe_huile": 3, "fuite_huile": 1}, True),
    "fuite_huile": S("Fuite d'huile visible", "moteur", {"fuite_huile": 3, "huile": 1}),
    "surchauffe": S("Surchauffe / aiguille de température haute", "refroid", {"liquide_refr": 3, "thermostat": 3, "ventilateur": 3, "pompe_eau": 2, "radiateur": 2, "joint_culasse": 2}, True),
    "perte_liquide": S("Perte de liquide de refroidissement", "refroid", {"liquide_refr": 3, "pompe_eau": 2, "radiateur": 2, "joint_culasse": 2}),
    "batterie_decharge": S("Batterie qui se décharge", "electrique", {"batterie": 3, "alternateur": 3, "parasite": 2, "cosses": 2}),
    "voyant_batterie": S("Voyant de charge allumé", "electrique", {"alternateur": 3, "courroie_acc": 3, "cosses": 1}),
    "eclairage": S("Feux ou éclairage défaillants", "electrique", {"ampoules": 3, "fusible_relais": 2, "cosses": 2}),
    "clim": S("La climatisation ne refroidit pas", "clim", {"clim_gaz": 3, "compresseur": 2, "condenseur": 2, "filtre_hab": 1, "fusible_relais": 1}),
    "bruit_freinage": S("Bruit au freinage (grincement)", "freinage", {"plaquettes": 3, "disques": 2, "etriers": 1}),
    "pedale_molle": S("Pédale de frein molle / longue", "freinage", {"liquide_frein": 3, "maitre_cyl": 2}, True),
    "vibration_freinage": S("Vibrations au freinage", "freinage", {"disques": 3, "rotules": 1}),
    "tire_cote": S("Le véhicule tire d'un côté", "trains", {"etriers": 2, "parallelisme": 3, "pneus": 2}),
    "voyant_abs": S("Voyant ABS allumé", "freinage", {"capteur_abs": 3, "fusible_relais": 2, "calculateur": 1}),
    "bruit_suspension": S("Claquements de suspension", "trains", {"rotules": 3, "amortisseurs": 2}),
    "vibration_volant": S("Vibrations dans le volant", "pneus", {"equilibrage": 3, "pneus": 2, "rotules": 2, "cardans": 1}),
    "direction_dure": S("Direction dure", "trains", {"direction_ass": 3, "courroie_acc": 2, "pneus": 1}),
    "embrayage_patine": S("L'embrayage patine", "transmission", {"embrayage": 3, "hydraulique_emb": 2}),
    "passage_vitesses": S("Passage des vitesses difficile", "transmission", {"hydraulique_emb": 3, "embrayage": 2, "huile_bv": 2}),
    "bruit_transmission": S("Craquements en braquage / bruit de roulement", "transmission", {"cardans": 3, "huile_bv": 1}),
    "bva_acoups": S("Boîte automatique : à-coups / patinage", "transmission", {"bva": 3, "huile_bv": 2, "capteur_vitesse": 1}),
}

# --------------------------------------------------------------------------- #
#  Mesures de référence (repères d'atelier)
# --------------------------------------------------------------------------- #
def _band(v, ok, warn):
    """ok/warn = (min, max) ; None = non borné."""
    def inside(b):
        lo, hi = b
        return (lo is None or v >= lo) and (hi is None or v <= hi)
    return "ok" if inside(ok) else "warn" if warn and inside(warn) else "fail"


MEASURES = {
    "batt_rest": dict(label="Tension batterie au repos", unit="V", system="electrique", ok=(12.4, 12.95), warn=(12.0, 13.2), causes={"batterie": 3, "parasite": 1}, step=0.01),
    "batt_crank": dict(label="Tension minimale au démarrage", unit="V", system="electrique", ok=(9.6, None), warn=(9.0, None), causes={"batterie": 3, "demarreur": 1, "cosses": 1}, step=0.01),
    "charge": dict(label="Tension de charge (moteur tournant)", unit="V", system="electrique", ok=(13.8, 14.8), warn=(13.2, 15.0), causes={"alternateur": 3, "courroie_acc": 1, "cosses": 1}, step=0.01),
    "idle_rpm": dict(label="Régime de ralenti moteur chaud", unit="tr/min", system="suralim", ok=(600, 950), warn=(500, 1200), causes={"papillon": 2, "prise_air": 2}, step=10),
    "coolant": dict(label="Température du liquide moteur chaud", unit="°C", system="refroid", ok=(80, 105), warn=(70, 110), causes={"thermostat": 2, "liquide_refr": 2, "ventilateur": 2, "capteur_temp": 1}, step=1),
    "stft": dict(label="Correction carburant court terme", unit="%", system="moteur", ok=(-10, 10), warn=(-20, 20), causes={}, step=0.1, trim=True),
    "ltft": dict(label="Correction carburant long terme", unit="%", system="moteur", ok=(-10, 10), warn=(-20, 20), causes={}, step=0.1, trim=True),
    "oil_pressure": dict(label="Pression d'huile au ralenti (chaud)", unit="bar", system="moteur", ok=(1.0, None), warn=(0.7, None), causes={"pompe_huile": 3, "huile": 2}, step=0.1),
    "compression": dict(label="Compression par cylindre (séparées par « ; »)", unit="bar", system="moteur", kind="list", causes={"compression": 3, "segments": 2, "joint_culasse": 1}),
    "pads_front": dict(label="Plaquettes avant (épaisseur)", unit="mm", system="freinage", ok=(4, None), warn=(3, None), causes={"plaquettes": 3}, step=0.5),
    "pads_rear": dict(label="Plaquettes / garnitures arrière", unit="mm", system="freinage", ok=(4, None), warn=(3, None), causes={"plaquettes": 3}, step=0.5),
    "brake_fluid": dict(label="Humidité du liquide de frein", unit="%", system="freinage", ok=(None, 2), warn=(None, 3), causes={"liquide_frein": 3}, step=0.1),
    "tread": dict(label="Profondeur de sculpture (pneu le plus usé)", unit="mm", system="pneus", ok=(3, None), warn=(1.6, None), causes={"pneus": 3}, step=0.1),
    "ac_outlet": dict(label="Température de soufflage climatisation", unit="°C", system="clim", ok=(None, 10), warn=(None, 14), causes={"clim_gaz": 3, "compresseur": 1, "condenseur": 1}, step=0.5),
}


def eval_measure(key, raw):
    m = MEASURES.get(key)
    if m is None or raw in (None, ""):
        return None
    if m.get("kind") == "list":
        try:
            vals = [float(x.replace(",", ".")) for x in re.split(r"[;\s/]+", str(raw).strip()) if x]
        except ValueError:
            return None
        if len(vals) < 2:
            return None
        hi, lo = max(vals), min(vals)
        spread = (hi - lo) / hi * 100 if hi else 0
        st = "ok" if spread <= 10 else "warn" if spread <= 15 else "fail"
        worst = [i + 1 for i, v in enumerate(vals) if v == lo]
        return dict(key=key, value=vals, status=st, text=f"Écart {spread:.0f} % (mini {lo:g} bar, cylindre {', '.join(map(str, worst))})",
                    causes=m["causes"] if st != "ok" else {})
    try:
        v = float(str(raw).replace(",", "."))
    except ValueError:
        return None
    st = _band(v, m["ok"], m["warn"])
    causes = dict(m["causes"]) if st != "ok" else {}
    if m.get("trim") and st != "ok":
        causes = {"prise_air": 3, "maf": 2, "pression_carb": 2, "filtre_carb": 1} if v > 0 else {"injecteurs": 3, "sonde_o2": 2, "pression_carb": 1}
    lo, hi = m["ok"]
    ref = (f"{lo:g}–{hi:g}" if lo is not None and hi is not None else f"mini {lo:g}" if lo is not None else f"maxi {hi:g}") + f" {m['unit']}"
    return dict(key=key, value=v, status=st, text=f"{v:g} {m['unit']} (repère {ref})", causes=causes)


# --------------------------------------------------------------------------- #
#  Points de contrôle visuels / fonctionnels
# --------------------------------------------------------------------------- #
CHECKS = {
    "moteur": [("huile", "Niveau et état de l'huile moteur", {"huile": 3}), ("fuites", "Absence de fuites (huile, carburant)", {"fuite_huile": 3}),
               ("courroie", "Courroie d'accessoires", {"courroie_acc": 3}), ("filtre_air", "Filtre à air", {"filtre_air": 3})],
    "refroid": [("niveau", "Niveau du liquide de refroidissement", {"liquide_refr": 3}), ("durites", "Durites et colliers", {"liquide_refr": 2}),
                ("ventilo", "Enclenchement du ventilateur", {"ventilateur": 3}), ("radiateur", "Radiateur (propreté, fuites)", {"radiateur": 2})],
    "electrique": [("cosses", "Cosses et fixation de la batterie", {"cosses": 3}), ("eclairage", "Éclairage et signalisation", {"ampoules": 3}),
                   ("voyants", "Voyants du tableau de bord", {"calculateur": 1})],
    "freinage": [("plaquettes", "Plaquettes / garnitures (visuel)", {"plaquettes": 3}), ("disques", "Disques de frein", {"disques": 3}),
                 ("liquide", "Niveau du liquide de frein", {"liquide_frein": 3}), ("flexibles", "Flexibles et canalisations", {"liquide_frein": 2, "etriers": 1}),
                 ("frein_main", "Frein de stationnement", {"etriers": 1})],
    "trains": [("amortisseurs", "Amortisseurs (fuites, efficacité)", {"amortisseurs": 3}), ("rotules", "Rotules, biellettes, silentblocs", {"rotules": 3}),
               ("direction", "Jeu de direction / liquide de DA", {"direction_ass": 2, "rotules": 1}), ("soufflets", "Soufflets de cardans", {"cardans": 3})],
    "pneus": [("usure", "Usure des pneus (régulière)", {"pneus": 2, "parallelisme": 2}), ("pression", "Pression des pneus", {"pneus": 2}),
              ("secours", "Roue de secours", {"pneus": 1})],
    "transmission": [("niveau_bv", "Niveau huile boîte / pont / transfert", {"huile_bv": 3}), ("embrayage", "Embrayage (garde, patinage)", {"embrayage": 3}),
                     ("fuites_bv", "Fuites boîte / pont", {"huile_bv": 2})],
}

CRITICAL_CHECKS = {("freinage", "liquide"), ("freinage", "flexibles"), ("freinage", "plaquettes"), ("moteur", "huile"), ("refroid", "niveau")}
CRITICAL_MEASURES = {"oil_pressure", "pads_front", "pads_rear", "brake_fluid", "tread", "coolant"}


def catalog():
    return {"systems": SYSTEMS, "symptoms": {k: {kk: vv for kk, vv in v.items() if kk != "causes"} for k, v in SYMPTOMS.items()},
            "measures": {k: {kk: vv for kk, vv in v.items() if kk not in ("causes",)} for k, v in MEASURES.items()},
            "checks": {s: [dict(id=i, label=l) for i, l, _ in items] for s, items in CHECKS.items()},
            "causes": {k: {"label": v["label"], "system": v["system"], "category": v["category"]} for k, v in CAUSES.items()}}


# --------------------------------------------------------------------------- #
#  Moteur d'analyse
# --------------------------------------------------------------------------- #
SEV_PENALTY = {H: 35, M: 20, L: 8}


def analyze(symptoms=(), codes=(), measures=None, checks=None, history_codes=()):
    """Croise symptômes, codes défaut, mesures et contrôles → causes probables classées,
    santé par système, niveau d'urgence et actions conseillées."""
    measures, checks = measures or {}, checks or {}
    score, evidence = {}, {}
    health = {s: 100 for s in SYSTEMS}
    critical = []

    def hit(cause, w, why):
        if cause not in CAUSES:
            return
        score[cause] = score.get(cause, 0) + w
        evidence.setdefault(cause, []).append(why)

    codes_out = []
    for raw in codes:
        info = lookup_dtc(raw)
        if not info:
            continue
        codes_out.append(info)
        health[info["system"]] = health.get(info["system"], 100) - SEV_PENALTY[info["severity"]]
        n = len(info["causes"])
        for i, c in enumerate(info["causes"]):
            hit(c, max(4 - i, 1) + (1 if n == 1 else 0), f"Code {info['code']}")
        if info["severity"] == H:
            critical.append(f"Code {info['code']} : {info['description']}")
        if info["code"] in history_codes:
            info["recurrent"] = True

    sym_out = []
    for sid in symptoms:
        s = SYMPTOMS.get(sid)
        if not s:
            continue
        sym_out.append(dict(id=sid, label=s["label"], system=s["system"]))
        health[s["system"]] -= 12
        for c, w in s["causes"].items():
            hit(c, w, s["label"])
        if s["critical"]:
            critical.append(s["label"])

    meas_out = []
    for key, raw in measures.items():
        r = eval_measure(key, raw)
        if not r:
            continue
        m = MEASURES[key]
        r.update(label=m["label"], system=m["system"], unit=m["unit"])
        meas_out.append(r)
        if r["status"] != "ok":
            health[m["system"]] -= 25 if r["status"] == "fail" else 10
            for c, w in r["causes"].items():
                hit(c, w + (1 if r["status"] == "fail" else 0), f"{m['label']} : {r['text']}")
            if r["status"] == "fail" and key in CRITICAL_MEASURES:
                critical.append(f"{m['label']} hors limite")

    chk_out = []
    for system, items in CHECKS.items():
        for cid, label, causes in items:
            st = (checks.get(system) or {}).get(cid)
            if st not in ("ok", "warn", "fail"):
                continue
            chk_out.append(dict(system=system, id=cid, label=label, status=st))
            if st != "ok":
                health[system] -= 20 if st == "fail" else 8
                for c, w in causes.items():
                    hit(c, w if st == "fail" else max(w - 1, 1), f"Contrôle : {label} ({'défaillant' if st == 'fail' else 'à surveiller'})")
                if st == "fail" and (system, cid) in CRITICAL_CHECKS:
                    critical.append(f"Contrôle défaillant : {label}")

    # pondération croisée : une cause confirmée par plusieurs sources différentes gagne en confiance
    ranked = []
    top = max(score.values()) if score else 1
    for c, sc in sorted(score.items(), key=lambda kv: -kv[1]):
        srcs = len(set(e.split(" :")[0].split(" ")[0] for e in evidence[c]))
        conf = min(95, round(100 * sc / (top + 3) + 5 * (srcs - 1)))
        ranked.append(dict(id=c, label=CAUSES[c]["label"], system=CAUSES[c]["system"], category=CAUSES[c]["category"],
                           confidence=max(conf, 5), evidence=list(dict.fromkeys(evidence[c]))[:5], checks=CAUSES[c]["checks"]))
    ranked = ranked[:8]

    touched = {x["system"] for x in codes_out + sym_out + meas_out + chk_out}
    systems = [dict(id=s, label=SYSTEMS[s], score=max(0, min(100, health[s]))) for s in SYSTEMS if s in touched]
    overall = round(sum(x["score"] for x in systems) / len(systems)) if systems else None
    worst = min((x["score"] for x in systems), default=100)
    if overall is not None:
        overall = min(overall, worst + 25)
    if critical:
        urgency = ("immobiliser", "Immobiliser le véhicule — intervention avant toute utilisation")
    elif worst < 60:
        urgency = ("rapide", "Intervention rapide recommandée")
    elif worst < 85:
        urgency = ("surveiller", "À surveiller — prévoir l'intervention")
    else:
        urgency = ("ok", "Bon état général")
    if not touched:
        urgency = ("vide", "Aucune donnée saisie")
    actions = []
    for r in ranked[:4]:
        for ch in r["checks"][:2]:
            if ch not in actions:
                actions.append(ch)
    categories = list(dict.fromkeys(r["category"] for r in ranked[:5]))
    return dict(codes=codes_out, symptoms=sym_out, measures=meas_out, checks=chk_out, causes=ranked, systems=systems,
                health=overall, urgency=urgency[0], urgency_label=urgency[1], critical=list(dict.fromkeys(critical)),
                actions=actions[:8], part_categories=categories)


# --------------------------------------------------------------------------- #
#  Décodage VIN / numéro de châssis
# --------------------------------------------------------------------------- #
WMI = {
    "JTD": "Toyota", "JTE": "Toyota", "JTM": "Toyota", "JTN": "Toyota", "JTF": "Toyota", "JTK": "Toyota", "JTH": "Lexus", "JT": "Toyota",
    "MR0": "Toyota (Thaïlande)", "MR1": "Toyota (Thaïlande)", "MR2": "Toyota (Thaïlande)", "MHF": "Toyota (Indonésie)", "AHT": "Toyota (Afrique du Sud)",
    "SB1": "Toyota (Royaume-Uni)", "NMT": "Toyota (Turquie)", "VNK": "Toyota (France)", "4T1": "Toyota (USA)", "5TD": "Toyota (USA)", "5TF": "Toyota (USA)", "2T1": "Toyota (Canada)", "6T1": "Toyota (Australie)",
    "JN": "Nissan", "SJN": "Nissan (Royaume-Uni)", "VSK": "Nissan (Espagne)", "MNT": "Nissan (Thaïlande)", "1N4": "Nissan (USA)", "1HG": "Honda (USA)", "3N1": "Nissan (Mexique)",
    "JA3": "Mitsubishi", "JA4": "Mitsubishi", "JMB": "Mitsubishi", "JMY": "Mitsubishi", "MMB": "Mitsubishi (Thaïlande)", "MMC": "Mitsubishi (Thaïlande)",
    "JAA": "Isuzu", "JAL": "Isuzu", "MPA": "Isuzu (Thaïlande)", "JH": "Honda", "SHH": "Honda (Royaume-Uni)", "JM": "Mazda", "JS": "Suzuki", "MA3": "Suzuki (Inde)", "TSM": "Suzuki (Hongrie)",
    "JF": "Subaru", "KMH": "Hyundai", "KMF": "Hyundai (utilitaire)", "TMA": "Hyundai (Tchéquie)", "MAL": "Hyundai (Inde)", "KNA": "Kia", "KNC": "Kia", "KND": "Kia", "U5Y": "Kia (Slovaquie)",
    "KL": "GM Daewoo / Chevrolet", "WDB": "Mercedes-Benz", "WDD": "Mercedes-Benz", "WDC": "Mercedes-Benz", "WDF": "Mercedes-Benz (utilitaire)",
    "WVW": "Volkswagen", "WV1": "Volkswagen (utilitaire)", "WV2": "Volkswagen (utilitaire)", "WAU": "Audi", "WBA": "BMW", "WBS": "BMW M", "WMW": "MINI",
    "VF1": "Renault", "VF3": "Peugeot", "VF7": "Citroën", "UU1": "Dacia", "VSS": "SEAT", "TMB": "Škoda", "ZFA": "Fiat", "SAL": "Land Rover", "SAJ": "Jaguar",
    "YV1": "Volvo", "1FA": "Ford (USA)", "1FT": "Ford (USA, utilitaire)", "WF0": "Ford (Allemagne)", "MAJ": "Ford (Inde)", "1G": "General Motors (USA)", "LSV": "Volkswagen (Chine)",
}
REGIONS = [("A", "H", "Afrique du Sud"), ("J", "J", "Japon"), ("K", "K", "Corée du Sud"), ("L", "L", "Chine"), ("MA", "ME", "Inde"), ("MF", "MK", "Indonésie"),
           ("ML", "MR", "Thaïlande"), ("NL", "NR", "Turquie"), ("S", "S", "Royaume-Uni"), ("TJ", "TP", "Tchéquie"), ("TR", "TV", "Hongrie"), ("U", "U", "Roumanie / Slovaquie"),
           ("VF", "VR", "France"), ("VS", "VW", "Espagne"), ("W", "W", "Allemagne"), ("Y", "Y", "Suède / Finlande"), ("Z", "Z", "Italie"),
           ("1", "1", "États-Unis"), ("4", "5", "États-Unis"), ("2", "2", "Canada"), ("3", "3", "Mexique"), ("6", "6", "Australie"), ("9", "9", "Brésil")]
YEAR_CODES = "ABCDEFGHJKLMNPRSTVWXY123456789"   # A=1980/2010 … 9=2009/2039
TRANSLIT = {**{str(i): i for i in range(10)}, **dict(zip("ABCDEFGH", range(1, 9))), **dict(zip("JKLMN", range(1, 6))), "P": 7, "R": 9,
            **dict(zip("STUVWXYZ", range(2, 10)))}
WEIGHTS = [8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2]

# Codes modèle des numéros de châssis japonais (importations) : repères usuels, à confirmer sur la plaque constructeur.
MODEL_CODES = [
    ("KUN15", "Toyota", "Hilux", "7e gén. (AN10/AN20)", 2004, 2015, "2KD-FTV", "Diesel"),
    ("KUN25", "Toyota", "Hilux", "7e gén. (AN10/AN20)", 2004, 2015, "2KD-FTV", "Diesel"),
    ("KUN26", "Toyota", "Hilux", "7e gén. (AN10/AN20)", 2004, 2015, "1KD-FTV", "Diesel"),
    ("GUN125", "Toyota", "Hilux", "8e gén. (AN120/AN130)", 2015, None, "2GD-FTV", "Diesel"),
    ("GUN126", "Toyota", "Hilux", "8e gén. (AN120/AN130)", 2015, None, "1GD-FTV", "Diesel"),
    ("KUN5", "Toyota", "Fortuner", "1re gén. (AN50/AN60)", 2005, 2015, None, "Diesel"),
    ("GUN155", "Toyota", "Fortuner", "2e gén. (AN150/AN160)", 2015, None, "2GD-FTV", "Diesel"),
    ("GUN156", "Toyota", "Fortuner", "2e gén. (AN150/AN160)", 2015, None, "1GD-FTV", "Diesel"),
    ("KDJ12", "Toyota", "Land Cruiser Prado", "J120", 2002, 2009, "1KD-FTV", "Diesel"),
    ("GRJ12", "Toyota", "Land Cruiser Prado", "J120", 2002, 2009, "1GR-FE", "Essence"),
    ("KDJ15", "Toyota", "Land Cruiser Prado", "J150", 2009, 2015, "1KD-FTV", "Diesel"),
    ("GRJ15", "Toyota", "Land Cruiser Prado", "J150", 2009, None, "1GR-FE", "Essence"),
    ("GDJ15", "Toyota", "Land Cruiser Prado", "J150", 2015, None, "1GD-FTV", "Diesel"),
    ("TRJ15", "Toyota", "Land Cruiser Prado", "J150", 2009, None, "2TR-FE", "Essence"),
    ("HZJ7", "Toyota", "Land Cruiser 70", "J70", 1990, None, "1HZ", "Diesel"),
    ("VDJ7", "Toyota", "Land Cruiser 70", "J70", 2007, None, "1VD-FTV", "Diesel"),
    ("GRJ7", "Toyota", "Land Cruiser 70", "J70", 2009, None, "1GR-FE", "Essence"),
    ("HZJ105", "Toyota", "Land Cruiser 105", "J100", 1998, 2007, "1HZ", "Diesel"),
    ("HDJ10", "Toyota", "Land Cruiser 100", "J100", 1998, 2007, "1HD-FTE", "Diesel"),
    ("UZJ10", "Toyota", "Land Cruiser 100", "J100", 1998, 2007, "2UZ-FE", "Essence"),
    ("VDJ20", "Toyota", "Land Cruiser 200", "J200", 2007, 2021, "1VD-FTV", "Diesel"),
    ("UZJ20", "Toyota", "Land Cruiser 200", "J200", 2007, 2012, "2UZ-FE", "Essence"),
    ("URJ20", "Toyota", "Land Cruiser 200", "J200", 2007, 2021, None, "Essence"),
    ("KDH20", "Toyota", "Hiace", "H200", 2004, 2019, "2KD-FTV", "Diesel"),
    ("TRH20", "Toyota", "Hiace", "H200", 2004, 2019, None, "Essence"),
    ("NZE12", "Toyota", "Corolla", "E120", 2000, 2006, "1NZ-FE", "Essence"),
    ("ZZE12", "Toyota", "Corolla", "E120", 2000, 2007, None, "Essence"),
    ("ZRE14", "Toyota", "Corolla", "E140", 2006, 2013, None, "Essence"),
    ("ZRE15", "Toyota", "Corolla", "E150", 2006, 2013, None, "Essence"),
    ("ACA2", "Toyota", "RAV4", "XA20", 2000, 2005, "1AZ-FE", "Essence"),
    ("ACA3", "Toyota", "RAV4", "XA30", 2005, 2012, None, "Essence"),
    ("Y61", "Nissan", "Patrol", "Y61", 1997, 2016, None, None),
    ("Y62", "Nissan", "Patrol", "Y62", 2010, None, "VK56VD", "Essence"),
    ("D40", "Nissan", "Navara", "D40", 2005, 2015, None, "Diesel"),
    ("D22", "Nissan", "Navara / NP300", "D22", 1997, 2008, None, None),
    ("E25", "Nissan", "Caravan / Urvan", "E25", 2001, 2012, None, None),
    ("V98W", "Mitsubishi", "Pajero", "4e gén. (V80/V90)", 2006, 2021, "4M41", "Diesel"),
    ("V88W", "Mitsubishi", "Pajero", "4e gén. (V80/V90)", 2006, 2021, "4M41", "Diesel"),
    ("V93W", "Mitsubishi", "Pajero", "4e gén. (V80/V90)", 2006, 2021, "6G75", "Essence"),
    ("V97W", "Mitsubishi", "Pajero", "4e gén. (V80/V90)", 2006, 2021, "6G75", "Essence"),
]
FRAME_RE = re.compile(r"^([A-Z]{1,5}\d{1,4}[A-Z]{0,2})[-\s]?(\d{4,8})$")


def _clean_vin(s):
    return re.sub(r"[\s.]", "", (s or "").upper())


def check_digit(vin):
    total = sum(TRANSLIT.get(ch, 0) * w for ch, w in zip(vin, WEIGHTS))
    r = total % 11
    return "X" if r == 10 else str(r)


def model_year(ch, ref_year=None):
    """Année probable (cycle de 30 ans) : la plus récente qui ne dépasse pas l'année suivante."""
    if ch not in YEAR_CODES:
        return None
    ref = (ref_year or date.today().year) + 1
    base = 1980 + YEAR_CODES.index(ch)
    while base + 30 <= ref:
        base += 30
    return base


# Base étendue des constructeurs (WMI = 3 premiers caractères du VIN) — toutes marques courantes.
# Format « Marque (pays d'assemblage) » ; le décodeur sépare marque et pays.
WMI.update({
    # Japon
    "JA3": "Mitsubishi", "JA4": "Mitsubishi", "JA7": "Mitsubishi", "JMB": "Mitsubishi", "JMY": "Mitsubishi", "JMA": "Mitsubishi",
    "JF1": "Subaru", "JF2": "Subaru", "JF3": "Subaru", "JHM": "Honda", "JHL": "Honda", "JHG": "Honda", "JHF": "Honda", "JH4": "Acura",
    "JM1": "Mazda", "JM3": "Mazda", "JM6": "Mazda", "JMZ": "Mazda", "JN1": "Nissan", "JN3": "Nissan", "JN6": "Nissan", "JN8": "Nissan",
    "JNK": "Infiniti", "JNR": "Infiniti", "JNA": "Nissan (utilitaire)", "JS1": "Suzuki", "JS2": "Suzuki", "JS3": "Suzuki", "JS4": "Suzuki", "JSA": "Suzuki",
    "JAA": "Isuzu", "JAB": "Isuzu", "JAC": "Isuzu", "JAL": "Isuzu", "JAM": "Isuzu", "JDA": "Daihatsu", "JD1": "Daihatsu", "JD2": "Daihatsu",
    "JT2": "Toyota", "JT3": "Toyota", "JT4": "Toyota", "JT6": "Lexus", "JT8": "Lexus", "JTJ": "Lexus", "JTL": "Toyota", "JTG": "Toyota", "JTB": "Toyota",
    "JHA": "Hino", "JHB": "Hino", "JHD": "Hino", "JLF": "Mitsubishi Fuso", "JL6": "Mitsubishi Fuso", "JNE": "UD Trucks",
    # Corée
    "KMH": "Hyundai", "KMF": "Hyundai (utilitaire)", "KMJ": "Hyundai (bus)", "KMC": "Hyundai (camion)", "KNA": "Kia", "KNB": "Kia", "KNC": "Kia",
    "KND": "Kia", "KNE": "Kia", "KNF": "Kia", "KNM": "Renault Samsung", "KPT": "SsangYong", "KPA": "SsangYong", "KL1": "Chevrolet (Corée)",
    "KL2": "Daewoo", "KL3": "Daewoo", "KL4": "Chevrolet (Corée)", "KL5": "Daewoo", "KL7": "Chevrolet (Corée)", "KL8": "Chevrolet (Corée)", "KLA": "Daewoo", "KLY": "Daewoo",
    # Chine
    "LFV": "Volkswagen (Chine)", "LSV": "Volkswagen (Chine)", "LBV": "BMW (Chine)", "LBE": "Hyundai (Chine)", "LDC": "Peugeot / Citroën (Chine)",
    "LGB": "Nissan (Chine)", "LGX": "BYD", "LC0": "BYD", "LGW": "Great Wall / Haval", "LVV": "Chery", "LVT": "Chery", "L6T": "Geely", "LB3": "Geely",
    "LS5": "Changan", "LS4": "Changan", "LJ1": "JAC", "LJ8": "JAC", "LVS": "Ford (Chine)", "LHG": "Honda (Chine)", "LVG": "Toyota (Chine)",
    "LFM": "Toyota (Chine)", "LTV": "Toyota (Chine)", "LZW": "Wuling", "LSG": "Chevrolet / Buick (Chine)", "LSJ": "MG", "LRW": "Tesla (Chine)",
    "LNB": "BAIC", "LGH": "Dongfeng", "LGJ": "Dongfeng", "LDN": "Soueast", "LFP": "FAW", "LFB": "FAW", "LFW": "FAW (camion)", "LRB": "Buick (Chine)",
    "LVH": "Honda (Chine)", "LKL": "Higer (bus)", "LZY": "Yutong (bus)", "LA6": "King Long (bus)", "LZZ": "Sinotruk / HOWO", "LZG": "Shacman",
    "LVA": "Foton", "LVB": "Foton", "LRD": "Foton", "LFZ": "Lifan", "LLV": "Lifan", "LUR": "Chery (Cowin)", "LMG": "GAC", "LXV": "Haima", "LWV": "Weichai", "LJS": "Jinbei",
    # Inde / Asie du Sud-Est
    "MA1": "Mahindra", "MA3": "Suzuki (Inde)", "MAK": "Honda (Inde)", "MAT": "Tata", "MBJ": "Toyota (Inde)", "MBH": "Suzuki (Inde)",
    "MB8": "Suzuki (Inde)", "MAJ": "Ford (Inde)", "MEE": "Renault (Inde)", "MC2": "Volvo / Eicher (Inde)", "MAN": "Mahindra",
    "MNB": "Ford (Thaïlande)", "MRH": "Honda (Thaïlande)", "MM8": "Mazda (Thaïlande)", "MMB": "Mitsubishi (Thaïlande)", "MMC": "Mitsubishi (Thaïlande)",
    "MP1": "Isuzu (Thaïlande)", "MPB": "Ford (Thaïlande)", "MHR": "Honda (Indonésie)", "MHK": "Daihatsu (Indonésie)", "MHY": "Suzuki (Indonésie)",
    "MK2": "Mitsubishi (Indonésie)", "MHL": "Mitsubishi (Indonésie)", "PL1": "Proton", "PM1": "BMW (Malaisie)", "PNA": "Peugeot (Malaisie)", "PN8": "Nissan (Malaisie)",
    "RL4": "Toyota (Vietnam)", "RLH": "Honda (Vietnam)", "RKL": "Kia (Vietnam)", "PR8": "Ford (Malaisie)",
    # Afrique
    "AAV": "Volkswagen (Afrique du Sud)", "AAA": "Audi (Afrique du Sud)", "AAM": "MAN (Afrique du Sud)", "ADM": "Chevrolet (Afrique du Sud)",
    "ADN": "Nissan (Afrique du Sud)", "AFA": "Ford (Afrique du Sud)", "ACV": "Isuzu (Afrique du Sud)", "AC5": "Hyundai (Afrique du Sud)", "AHM": "Honda (Afrique du Sud)",
    "MDH": "Nissan (Égypte)", "MC1": "Mercedes-Benz (Égypte)",
    # Europe
    "WVW": "Volkswagen", "WV1": "Volkswagen (utilitaire)", "WV2": "Volkswagen (utilitaire)", "WV3": "Volkswagen (camion)", "WVG": "Volkswagen (SUV)",
    "WAU": "Audi", "WA1": "Audi (SUV)", "WUA": "Audi", "TRU": "Audi (Hongrie)", "WBA": "BMW", "WBS": "BMW M", "WBY": "BMW (électrique)", "WBX": "BMW (SUV)",
    "WDB": "Mercedes-Benz", "WDD": "Mercedes-Benz", "WDC": "Mercedes-Benz (SUV)", "WDF": "Mercedes-Benz (utilitaire)", "WD3": "Mercedes-Benz (Sprinter)",
    "WD4": "Mercedes-Benz (Sprinter)", "W1K": "Mercedes-Benz", "W1N": "Mercedes-Benz (SUV)", "W1V": "Mercedes-Benz (utilitaire)", "W1T": "Mercedes-Benz (camion)",
    "WP0": "Porsche", "WP1": "Porsche (SUV)", "WME": "Smart", "W0L": "Opel", "W0V": "Opel", "WF0": "Ford (Allemagne)", "WMA": "MAN", "WMW": "MINI",
    "WJM": "Iveco", "ZCF": "Iveco", "VF1": "Renault", "VF6": "Renault Trucks", "VF8": "Renault", "VF3": "Peugeot", "VR3": "Peugeot", "VF7": "Citroën",
    "VR7": "Citroën", "VR1": "DS", "UU1": "Dacia", "UU3": "Dacia", "ZFA": "Fiat", "ZFC": "Fiat (utilitaire)", "ZFF": "Ferrari", "ZAR": "Alfa Romeo",
    "ZLA": "Lancia", "ZAM": "Maserati", "ZHW": "Lamborghini", "ZDF": "Ferrari", "VSS": "SEAT", "VS6": "Ford (Espagne)", "VWV": "Volkswagen (Espagne)",
    "TMB": "Škoda", "TMA": "Hyundai (Tchéquie)", "TMK": "Karosa / Iveco", "SAL": "Land Rover", "SAJ": "Jaguar", "SAD": "Jaguar (SUV)", "SAR": "Rover",
    "SCC": "Lotus", "SCF": "Aston Martin", "SCA": "Rolls-Royce", "SCB": "Bentley", "SHH": "Honda (Royaume-Uni)", "SHS": "Honda (Royaume-Uni)",
    "SJN": "Nissan (Royaume-Uni)", "SMT": "Triumph", "YV1": "Volvo", "YV4": "Volvo (SUV)", "YV2": "Volvo (camion)", "YV3": "Volvo (bus)",
    "YS3": "Saab", "YS2": "Scania", "YS4": "Scania (bus)", "XLR": "DAF", "XTA": "Lada", "XW8": "Volkswagen (Russie)", "NM0": "Ford (Turquie)",
    "NLH": "Hyundai (Turquie)", "NM4": "Tofaş / Fiat (Turquie)", "VNV": "Renault (France)",
    # Amériques
    "1G1": "Chevrolet (USA)", "1G4": "Buick (USA)", "1G6": "Cadillac (USA)", "1GC": "Chevrolet (camion, USA)", "1GT": "GMC (USA)", "1GN": "Chevrolet (SUV, USA)",
    "1GK": "GMC (USA)", "1GY": "Cadillac (USA)", "2G1": "Chevrolet (Canada)", "3G1": "Chevrolet (Mexique)", "3GN": "Chevrolet (Mexique)",
    "1FA": "Ford (USA)", "1FT": "Ford (camion, USA)", "1FM": "Ford (SUV, USA)", "1FD": "Ford (USA)", "1LN": "Lincoln (USA)", "2FM": "Ford (Canada)",
    "3FA": "Ford (Mexique)", "1C3": "Chrysler (USA)", "1C4": "Jeep / Chrysler (USA)", "1C6": "RAM (USA)", "1J4": "Jeep (USA)", "1J8": "Jeep (USA)",
    "1D7": "Dodge (USA)", "2C3": "Chrysler / Dodge (Canada)", "2C4": "Chrysler (Canada)", "3C4": "Chrysler (Mexique)", "3C6": "RAM (Mexique)",
    "1HG": "Honda (USA)", "2HG": "Honda (Canada)", "2HK": "Honda (Canada)", "5J6": "Honda (USA)", "5FN": "Honda (USA)", "19X": "Honda (USA)", "19U": "Acura (USA)",
    "1N4": "Nissan (USA)", "1N6": "Nissan (USA)", "5N1": "Nissan (USA)", "4S3": "Subaru (USA)", "4S4": "Subaru (USA)", "5YJ": "Tesla (USA)", "7SA": "Tesla (USA)",
    "3VW": "Volkswagen (Mexique)", "1VW": "Volkswagen (USA)", "5NP": "Hyundai (USA)", "5NM": "Hyundai (USA)", "5XY": "Kia (USA)", "5XX": "Kia (USA)",
    "4JG": "Mercedes-Benz (USA)", "5UX": "BMW (USA)", "4T3": "Toyota (USA)", "4T4": "Toyota (USA)", "5TB": "Toyota (USA)", "5TE": "Toyota (USA)",
    "2T3": "Toyota (Canada)", "3TM": "Toyota (Mexique)", "JTDK": "Toyota", "4A3": "Mitsubishi (USA)", "4A4": "Mitsubishi (USA)", "4M2": "Mercury (USA)",
    "9BW": "Volkswagen (Brésil)", "9BG": "Chevrolet (Brésil)", "9BD": "Fiat (Brésil)", "93H": "Honda (Brésil)", "9BR": "Toyota (Brésil)", "9BF": "Ford (Brésil)",
    "94D": "Nissan (Brésil)", "936": "Peugeot (Brésil)", "935": "Citroën (Brésil)", "93Y": "Renault (Brésil)", "8AJ": "Toyota (Argentine)", "8AF": "Ford (Argentine)",
    "8AP": "Fiat (Argentine)", "8AD": "Peugeot (Argentine)", "8AW": "Volkswagen (Argentine)",
    # Océanie
    "6FP": "Ford (Australie)", "6G1": "Holden", "6G2": "Pontiac (Australie)", "6MM": "Mitsubishi (Australie)", "7A1": "Mitsubishi (Nouvelle-Zélande)",
})
WMI = {k: v for k, v in WMI.items() if len(k) <= 3}

def _region(vin):
    a = vin[:2]
    for lo, hi, name in REGIONS:
        n = len(lo)
        if lo <= a[:n] <= hi:
            return name
    return None


def decode(raw, models=None):
    """Décode un VIN 17 caractères ou un numéro de châssis japonais (ex. KUN25-0123456).
    `models` : entrées de la table vehicle_models (base + apprentissage atelier)."""
    s = _clean_vin(raw)
    fixed = None
    if len(s) == 17 and re.search(r"[IOQ]", s):   # erreurs de saisie fréquentes : O/Q → 0, I → 1
        fixed = s.translate(str.maketrans({"O": "0", "Q": "0", "I": "1"}))
        if re.fullmatch(r"[A-HJ-NPR-Z0-9]{17}", fixed):
            s = fixed
        else:
            fixed = None
    models = models if models is not None else [dict(code_prefix=m[0], brand=m[1], model=m[2], generation=m[3], year_from=m[4], year_to=m[5],
                                                         engine_code=m[6], fuel=m[7], vin_prefix=None, source="base") for m in MODEL_CODES]
    out = dict(input=raw, normalized=s, kind=None, valid=False, warnings=[], brand=None, country=None, year=None,
               model=None, model_code=None, engine_code=None, fuel=None, generation=None, serial=None, match=None)
    if not s:
        out["warnings"].append("Numéro vide")
        return out
    if fixed:
        out["warnings"].append(f"Saisie corrigée : un VIN ne contient jamais I, O ni Q (lu {fixed}).")
        out["corrected"] = True
    if len(s) == 17 and re.fullmatch(r"[A-HJ-NPR-Z0-9]{17}", s):
        out.update(kind="vin", wmi=s[:3], vds=s[3:9], vis=s[9:], serial=s[11:], plant=s[10])
        maker = WMI.get(s[:3]) or WMI.get(s[:2])
        if maker:
            m_ = re.match(r"^(.*?)\s*\((.*)\)$", maker)
            out["brand"] = m_.group(1) if m_ else maker
            if m_ and not re.search(r"utilitaire|camion|SUV|bus|électrique|Sprinter|M$", m_.group(2)):
                out["assembly"] = m_.group(2)
            elif m_:
                out["vehicle_type"] = m_.group(2)
        out["country"] = _region(s)
        out["year"] = model_year(s[9])
        cd = check_digit(s)
        out["check_digit"] = dict(expected=cd, found=s[8], ok=cd == s[8])
        out["valid"] = True
        if s[0] in "145" or s[0] in "23":
            if cd != s[8]:
                out["warnings"].append(f"Chiffre de contrôle invalide (attendu {cd}) : vérifiez la saisie.")
        elif cd != s[8]:
            out["warnings"].append("Chiffre de contrôle non conforme à la norme nord-américaine (normal pour de nombreux véhicules hors Amérique du Nord).")
        best = None
        for m in models:
            vp = (m.get("vin_prefix") or "").upper()
            if vp and s.startswith(vp) and (best is None or len(vp) > len(best["vin_prefix"])):
                best = m
        if best:
            out.update(model=best["model"], model_code=best.get("code_prefix"), engine_code=best.get("engine_code"), fuel=best.get("fuel"),
                       generation=best.get("generation"), match=dict(by="vin_prefix", prefix=best["vin_prefix"], source=best.get("source")))
            out["brand"] = best.get("brand") or out["brand"]
        if not out["brand"]:
            out["warnings"].append("Constructeur (WMI) non reconnu dans la base embarquée.")
        return out
    if len(s) == 17:
        bad = sorted(set(ch for ch in s if ch in "IOQ"))
        out["warnings"].append("Un VIN ne contient jamais les lettres I, O ou Q" + (f" (trouvé : {', '.join(bad)})" if bad else "") + ".")
        out["kind"] = "vin"
        return out
    fm = FRAME_RE.match(re.sub(r"\s+", "-", (raw or "").strip().upper()).replace("—", "-"))
    if fm:
        code, serial = fm.group(1), fm.group(2)
        out.update(kind="frame", serial=serial, model_code=code, valid=True, country="Japon (numéro de châssis)")
        best, best_score = None, 0
        for m in models:
            cp = (m.get("code_prefix") or "").upper()
            # Toyota : le code commence par le préfixe (KUN25) ; Nissan : préfixe de variante avant le code (WGY61, WRGY61…)
            sc = 100 + len(cp) if cp and code.startswith(cp) else len(cp) if cp and len(cp) >= 3 and cp in code else 0
            if sc > best_score:
                best, best_score = m, sc
        if best:
            out.update(brand=best["brand"], model=best["model"], generation=best.get("generation"), engine_code=best.get("engine_code"), fuel=best.get("fuel"),
                       year_range=[best.get("year_from"), best.get("year_to")], match=dict(by="model_code", prefix=best["code_prefix"], source=best.get("source")))
            if not best.get("engine_code"):
                out["warnings"].append("Plusieurs moteurs possibles pour ce code : lisez le code moteur sur la plaque constructeur.")
        else:
            out["warnings"].append("Code modèle inconnu de la base : ajoutez-le dans « Modèles & codes » pour les prochaines recherches.")
        out["warnings"].append("Numéro de châssis japonais : l'année n'est pas codée, saisissez-la depuis la carte grise.")
        return out
    out["warnings"].append("Format non reconnu : un VIN fait 17 caractères ; un numéro de châssis japonais ressemble à KUN25-0123456.")
    return out
