# Quick Start Guide 🚀

## Current Status

✅ **Application Built** - All Python modules created and tested  
✅ **Groq AI Working** - Multi-language support (es, fr, de, pt, pt-BR, hi, pl-PL, etc.)  
✅ **Backup Workflow** - Full project exports for safety  
✅ **Streaming Logic** - Optimized chunked processing (Fetch 5 → Translate 5 → Upload)  
✅ **Dependencies Installed** - All packages ready  

## Test Groq Now (No Setup Needed!)

```bash
cd /Users/deepshikhasingh/Desktop/2026/projects/tolgee-tranalion
venv/bin/python test_groq.py
```

This will demonstrate AI translations without requiring Tolgee.

## Next: Setup Tolgee

### Option 1: Docker (Recommended)

1. **Install Docker Desktop:**
   - Download: https://www.docker.com/products/docker-desktop
   - Install and start Docker

2. **Run setup script:**
   ```bash
   ./setup.sh
   ```

3. **Access Tolgee:**
   - Open: http://localhost:8080
   - Login: `admin` / `admin`

### Option 2: Tolgee Cloud (No Installation)

1. **Sign up:** https://app.tolgee.io
2. **Update `.env`:**
   ```bash
   TOLGEE_API_URL=https://app.tolgee.io
   TOLGEE_API_KEY=<your-key>
   TOLGEE_PROJECT_ID=<your-id>
   ```

## Create Tolgee Project

1. Create new project in Tolgee
2. Add languages:
   - Base: English (en)
   - Targets: Any supported language (e.g., es, pt-BR, hi)
3. Add some keys with English text
4. Leave target languages empty (they'll be auto-translated)
5. Go to **Project Settings → API Keys**
6. Generate API key and copy the project ID
7. Update `.env` file with real values

## Working with the CLI

**Always run these commands from the project root:**

```bash
# 1. First, create a backup (Safety First!)
python src/main.py backup

# 2. Test connections
python src/main.py test-connection

# 3. Check what needs translation
python src/main.py check

# 4. Start the translation process
python src/main.py translate
```

## Commands Reference

| Command | Description |
|---------|-------------|
| `python src/main.py backup` | Download full project export as ZIP |
| `python src/main.py test-connection` | Verify API connectivity |
| `python src/main.py check` | View translation statistics |
| `python src/main.py translate` | Run full automation (Chunked Mode) |
| `python src/main.py translate -l es` | Translate specific language |
| `python src/main.py translate --dry-run` | Preview without changes |

## What Happens

1. 📥 **Streaming Fetch**: Pulls untranslated keys from Tolgee in batches of 5.
2. 🤖 **Real-time AI**: Sends each batch to Groq AI immediately.
3. ✨ **Professional Translation**: Context-aware translation with placeholder protection.
4. 📤 **Immediate Upload**: Saves results back to Tolgee as they arrive.
5. 🏷️ **Labeling**: Adds "ai-review" label for final human approval.

**Your existing translations are NEVER touched!**

## Files You Need to Know

- `.env` - Your configuration (Groq key already set!)
- `backups/` - Where project backups are stored
- `reports/` - Detailed CSV/Markdown run summaries
- `logs/translation.log` - Full audit trail (DEBUG level enabled)
- `src/main.py` - Main CLI application

---

For detailed documentation, see [README.md](README.md).
