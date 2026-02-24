"""
One-time setup script — installs all dependencies in the correct order.
Run this instead of `pip install -r requirements.txt` to avoid conflicts.

Usage:
    python setup.py
"""
import subprocess, sys

def pip(*args):
    subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet", *args])

print("=" * 55)
print("  Valid Person Finder — Dependency Setup")
print("=" * 55)
print()
print("Step 1/4  Core packages...")
pip("flask==3.0.0", "flask-cors==4.0.0", "requests==2.31.0",
    "beautifulsoup4==4.12.3", "openpyxl==3.1.2",
    "python-dotenv==1.0.0", "lxml==5.1.0",
    "duckduckgo-search>=5.3.0", "groq>=0.9.0")

print("Step 2/4  Pinning openai to 1.83.x (required by crewai)...")
pip("openai~=1.83.0")

print("Step 3/4  Installing litellm 1.74.x (compatible with openai 1.83)...")
pip("litellm~=1.74.9")

print("Step 4/4  Installing crewai + typer...")
pip("crewai==1.9.3", "typer>=0.24.0")

# Quick sanity check
print()
print("Verifying...")
try:
    from crewai.llm import LITELLM_AVAILABLE
    status = "OK" if LITELLM_AVAILABLE else "BROKEN"
    print(f"  CrewAI + LiteLLM:  {status}")
except Exception as e:
    print(f"  CrewAI import error: {e}")

import openai, groq
print(f"  openai:            {openai.__version__}")
print(f"  groq:              {groq.__version__}")

print()
print("=" * 55)
print("  Setup complete!")
print("=" * 55)
print()
print("Next steps:")
print("  1. Copy .env.example to .env")
print("  2. Add your GROQ_API_KEY (free at console.groq.com)")
print("  3. cd backend && python app.py")
