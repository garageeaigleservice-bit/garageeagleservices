"""Point d'entrée Vercel (fonction Python serverless) : toute requête est routée vers l'application Flask."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from server.app import create_app  # noqa: E402

app = create_app(background=False)
