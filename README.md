# Bertrand Desktop

Bertrand is a little robot powered by a local AI model, designed to assist
you and brighten up your day.

Bertrand est un compagnon de bureau en pixel art, développé pour Windows avec
une cible macOS expérimentale. L'application reste locale : elle ne lit ni le
contenu des fenêtres ni les frappes clavier, et n'envoie pas les conversations
à un service distant.

## Installation

Prérequis : Windows 11 et Python avec prise en charge de PySide6 (testé avec
Python 3.14).

Dans PowerShell, depuis le dossier du projet :

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

Pour ouvrir directement les options en développement :

```powershell
.\.venv\Scripts\python.exe settings_main.py
```

L'environnement virtuel reste dans le dossier du projet et ne demande pas de
droits administrateur. La dépendance graphique est PySide6-Essentials; Pillow
et les modules Qt non utilisés ne sont pas nécessaires.

## Fonctionnalités

- Robot pixel art redimensionné sans lissage, clignements doubles, regard,
  balancement d'antenne, petits bonds, scintillements et salut de la main.
- Expressions de repos, joie, surprise, tristesse, curiosité, réflexion,
  confusion, colère, fatigue, sommeil/réveil, concentration, jeu et danse.
- Personnalisation rapide de la tête, des yeux, de la bouche, des joues, des
  couleurs et accessoires, avec aperçu immédiat.
- Éditeur 32 × 32 avec crayon, gomme, palette, annuler/rétablir et aperçu.
- Profils JSON nommés, chargeables et enregistrés dans le dossier configuré.
- Thèmes pastel, rétro monochrome, néon et personnalisé.
- Réglages persistants : taille, vitesse, luminosité, réactions, IA locale,
  fréquence des remarques, mode silencieux, dossier de données et démarrage
  automatique Windows (clé utilisateur).
- Réactions configurables par nom d'exécutable actif (par exemple
  `code.exe = focused`); activées par défaut et désactivables dans les réglages.
  Seul le nom du processus est interrogé. Bertrand et ses outils sont exclus de
  la détection; passer sur la fenêtre de Bertrand ne réinitialise plus la
  dernière application externe suivie. À la première ouverture après cette
  mise à jour, les anciens réglages sont migrés vers l'activation des réactions;
  tu peux ensuite les désactiver. Les éditeurs, suites bureautiques, terminaux,
  navigateurs, applications de discussion, lecteurs musicaux et plusieurs jeux
  ont des expressions dédiées.
- Champ de message minimal et bulle BD temporaire; aucune liste ou archive
  visible de conversations. Le contexte IA reste en mémoire et peut être effacé.
- Le compagnon est une fenêtre Windows flottante sans bordure, translucide,
  toujours au premier plan et sans prise de focus clavier. Les zones pixels
  réellement transparentes renvoient les clics aux fenêtres dessous; le robot
  reste saisissable et déplaçable à la souris. Son empreinte s'ajuste au réglage
  de taille du personnage sans ajouter de zone transparente superflue.
- Le champ de conversation et le bouton Envoyer sont dans un petit panneau
  indépendant ouvert depuis le menu clic droit du robot. Fermer ce panneau le
  masque sans fermer Bertrand. La bulle suit le robot et se replace dans les
  limites de l'écran; elle laisse également passer les clics.
- Un moteur physique léger indépendant de l'IA gère la gravité, l'inertie, les
  limites des écrans et les collisions balayées avec les contours des fenêtres :
  dessus, côtés et dessous. Bertrand atterrit, se cogne, est dégagé si une fenêtre
  s'ouvre sous lui, peut sauter d'une fenêtre proche à une autre, attraper un
  rebord, s'y suspendre, se balancer puis grimper.
- Le moteur de rendu vise 30 images/s avec une minuterie Qt précise à 33 ms.
  Les sprites pixel art sont mis en cache et agrandis sans interpolation; la
  mesure locale a donné environ 30 images/s sur trois secondes.
- Les poses et orientations (face, profil, trois-quarts, dos) sont séparées des
  expressions et de l'apparence. Un clic sur le robot le fait sursauter; le
  glisser le suspend au curseur, anime son balancement et le relâcher le fait
  retomber. Il suit le curseur du regard.
- Les fenêtres visibles sont observées par position uniquement. Le compagnon
  peut réagir visuellement aux fenêtres qui apparaissent ou bougent près de lui,
  sans lire leur contenu ni agir dessus. Les positions natives sont converties
  en coordonnées Qt par écran pour gérer les facteurs DPI mixtes.
- Un moteur de comportements pondérés choisit marche, course, saut, regard,
  suspension ou escalade selon le profil; il limite les répétitions, respecte
  chaque option de comportement et attend l'intervalle moyen réglé.
- Le contact physique suit la boîte opaque du sprite dans les coordonnées
  logiques de Qt, et non le rectangle plus grand de la fenêtre transparente.
  L'overlay optionnel des réglages affiche la boîte, le point de contact, les
  plateformes locales et la position physique sans intercepter les clics.
- Le sprite pixel art par défaut reprend le robot du nouveau visuel fourni;
  ses expressions et ses gestes restent animés indépendamment. Bertrand peut
  faire quelques bêtises visuelles hors ligne (petite danse, trébuchement
  simulé, regard curieux ou signe de la main). Le profil Calme n'en déclenche
  pas; l'option, la fréquence et le délai minimal sont réglables. Une activité
  utilisateur interrompt ces animations; aucune bêtise ne masque désormais
  Bertrand.
- Les poussées réelles de fenêtres sont désactivées par défaut. Si elles sont
  explicitement activées, Bertrand ne pousse qu'une fenêtre non active et non
  maximisée, un pixel à la fois, dans la zone de travail de son écran, avec une
  distance maximale réglable. Les processus système protégés sont exclus; une
  opération refusée par Windows est annulée. Aucune fenêtre n'est fermée,
  redimensionnée ou mise au premier plan.
- Bertrand peut s'endormir après une période d'inactivité réglable et se réveiller
  quand Windows détecte une nouvelle activité. Les options Comportement règlent
  autonomie, marche, course, sauts, escalade, curseur, observation des fenêtres,
  vitesse, fréquence des initiatives, sommeil et profils Calme/Normal/Farceur.
- En veille, Bertrand dort dans un lit pixel art avec des « Z » qui flottent.
- Le sprite isolé du robot du nouveau concept est conservé dans
  `assets\bertrand-default.png`, avec la planche d'origine dans
  `assets\bertrand-v2-concept.png`. Le build Windows embarque le sprite;
  expressions, clignements et poses restent animés par le moteur local.
- Paramètres et personnalisation dans une application séparée; les menus ont
  des bordures nettes et carrées façon pixel art.
- Réponses hors ligne intégrées pour les salutations, l'heure, la date, les
  blagues, l'identité de Bertrand, quelques questions sur ses capacités, etc.
  Les questions non reconnues sont transmises à l'IA locale si elle est activée.
  L'IA peut proposer un marqueur d'intention parmi une liste fermée de mouvements;
  le moteur vérifie l'autonomie, le contexte et les options avant de l'accepter.
  Elle ne pilote jamais directement l'animation ni Windows.
- Remarques spontanées espacées aléatoirement autour de la fréquence choisie,
  avec des questions légères, sans répétition avant épuisement de la liste de secours.

## IA locale (facultative)

Le moteur et le modèle ne sont pas installés ni téléchargés automatiquement.
Pour activer la génération :

1. Installe `llama-cpp-python` dans l'environnement du projet :

   ```powershell
   .\.venv\Scripts\python.exe -m pip install -r requirements-ai.txt
   ```

2. Fournis toi-même un modèle GGUF compatible avec llama.cpp (Qwen3-0.6B
   quantifié 4 bits est un candidat léger).
3. Dans **Réglages → Compagnon**, active l'IA et sélectionne le fichier `.gguf`.
4. Si tu utilises les exécutables, lance `.\build_windows.cmd` après
   l'installation du moteur. PyInstaller inclut alors explicitement `llama_cpp`
   dans `Bertrand.exe`; installer le moteur dans un autre Python ou après la
   compilation ne suffit pas. `BertrandParametres.exe` n'a pas besoin du moteur.

`requirements-ai.txt` utilise l'index officiel des roues CPU Windows de
`llama-cpp-python`, ce qui évite normalement de compiler llama.cpp localement.
Si aucune roue compatible n'est trouvée, l'installation depuis les sources
nécessite un compilateur C++ et CMake; utilise alors une version Python prise en
charge par le paquet et installe le moteur dans le même `.venv` que PyInstaller.

La génération tourne dans un thread séparé; les animations et la fenêtre
restent réactives. Si le moteur manque ou si le modèle est incompatible,
Bertrand affiche l'erreur technique dans sa bulle. La compatibilité des roues
llama.cpp varie selon Python et la machine; ne contourne pas les restrictions
d'installation d'un ordinateur administré.

Les remarques pré-écrites restent disponibles hors ligne sans modèle. Aucun
résultat généré par un modèle n'a été validé dans ce dépôt, faute de modèle
fourni.

## Construire l'exécutable Windows

PyInstaller est séparé des dépendances normales. Depuis PowerShell :

```powershell
.\build_windows.cmd
```

Les résultats v6 sont `dist\release-v6\Bertrand.exe` et
`dist\release-v6\BertrandParametres.exe`.
Garde-les dans le même dossier : Bertrand ouvre ainsi l'application des
paramètres depuis son menu clic droit. Les changements de paramètres sont
rechargés lorsque Bertrand reprend le focus. Le moteur `llama-cpp-python` doit
être installé dans `.venv` avant la compilation pour être inclus dans
`Bertrand.exe`; aucun modèle GGUF n'est embarqué ou téléchargé. Le script
signale explicitement si l'exécutable sera compilé sans le moteur. Le premier
lancement peut prendre quelques secondes pendant l'extraction temporaire des
fichiers PyInstaller.

## Préparer une version macOS

PyInstaller ne peut pas produire une application macOS depuis Windows. Sur un
Mac, avec Xcode Command Line Tools et Python 3 installés, exécute :

```bash
chmod +x build_macos.sh
./build_macos.sh
```

Le script crée `dist/release-v6-macos/Bertrand.app` et
`dist/release-v6-macos/BertrandParametres.app` pour l'architecture native du
Python utilisé. Pour inclure l'IA locale avec Metal, lance-le avec
`BERTRAND_WITH_LOCAL_AI=1`; cette compilation de llama.cpp peut nécessiter les
outils CMake et un compilateur fournis par Xcode. Aucun modèle GGUF n'est inclus.
Les applications produites ne sont ni signées ni notariées et doivent être
validées sur un Mac avant distribution. Cette cible macOS est expérimentale :
les réactions Windows, collisions de fenêtres, poussées et démarrage Windows
restent propres à Windows.

La roue CPU actuellement proposée peut utiliser des instructions que certains
processeurs ne prennent pas en charge. Sur la machine de développement (Celeron
N4500), llama.cpp renvoie `0xc000001d`; l'IA locale ne peut donc pas être
confirmée fonctionnelle sur ce processeur, même si le moteur est inclus dans
l'exécutable. Les réponses hors ligne restent disponibles.

## Mouvements V2 — portée et limites

Le moteur de mouvement et les poses fonctionnent sans modèle. La marche, la
course, les sauts entre fenêtres proches, les rebords accessibles, les chocs
latéraux/verticaux et le dégagement après l'ouverture d'une fenêtre sont gérés
par collisions géométriques balayées. La détection utilise les rectangles natifs
des fenêtres de premier niveau, leurs zones visibles estimées par ordre Z et les
limites DWM; elle ne lit ni titre, ni contenu, ni contrôles enfants. Les régions
transparentes d'une fenêtre et certains effets natifs restent des approximations
géométriques. Le déplacement réel d'une fenêtre n'est disponible qu'après
activation explicite; il reste limité aux fenêtres non actives et non maximisées.

Les exécutables ont été compilés et démarrés sur Windows. Le hit-test de
transparence est couvert par les tests Qt, mais le clic traversant réel n'a pas
encore été vérifié manuellement sur plusieurs applications. Les configurations
matérielles multi-écrans et DPI mixtes ne sont pas toutes disponibles pour une
validation physique; le calcul tient compte de la géométrie et du facteur
d'échelle signalés par Windows/Qt.

Par défaut, Bertrand ne déplace aucune fenêtre. Si l'option de poussée est
activée, il peut seulement déplacer par petites étapes une fenêtre d'application
non active, sans la redimensionner ni la mettre au premier plan. Les fenêtres
système protégées et les zones hors écran sont exclues. Il ne ferme aucune
fenêtre, ne clique ni ne tape à la place de l'utilisateur, et n'exécute aucune
commande système.

## Données et vie privée

- Les paramètres sont enregistrés via `QSettings` dans le profil Windows.
- Les personnages sont des fichiers JSON versionnés dans le dossier local configurable.
- Le contexte de discussion n'est pas écrit sur disque.
- Le curseur est lu via Qt et les fenêtres visibles via leurs rectangles natifs;
  la conversion d'échelle ne collecte pas leurs titres ni leur contenu.
- La détection d'application utilise l'API Windows pour demander uniquement le
  chemin de l'exécutable au premier plan. La détection des fenêtres visibles
  conserve leurs rectangles, sans lire titre, contenu ou frappes. Le nom du
  processus d'une fenêtre n'est interrogé que pour appliquer les exclusions de
  sécurité lorsqu'une poussée réelle a été activée.
- Le mode silencieux coupe les remarques spontanées; le bouton sommeil les
  suspend aussi.

## Tests

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Les tests couvrent le rendu pixel, les poses de mouvement et orientations,
les profils et réglages, marche/saut/chute/atterrissage/escalade, la validation
d'intentions IA, le clic traversant simulé, la bulle, la veille/réactivation,
le panneau de saisie, l'éditeur, la mémoire limitée et le mode hors ligne.

## Organisation

- `app/` : démarrage, fenêtre, réglages, thèmes et lancement Windows
- `character/` : apparence portable, expressions, poses, comportements et physique 2D
- `customization/` : profils, personnalisation rapide et éditeur pixel
- `chat/` : bulle, contexte éphémère, remarques et adaptateur llama.cpp
- `integrations/` : détection Windows de l'application active, du curseur et des rectangles de fenêtres
- `tests/` : tests unitaires et tests Qt hors écran

La compilation macOS expérimentale est décrite ci-dessus. La communication
série vers un ESP32-S3 n'est pas développée dans cette version.
