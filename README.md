# Daily Report Presentation Generator

Website jo aapki daily photos ko upload karke automatically PPTX presentation
bana deti hai (A4 Landscape, aapki sample design ke mutabiq).

## Features
- Categories add/delete/search (max 30)
- Bulk image upload — automatically 2-2 images per slide
- Har slide: category header (title+subtitle), border, watermark background, date
- Image replace, slide delete
- Live counter (slides / images)
- "Download PPTX" button
- Background/design template khud upload/replace kar sakte hain

## Local par chalane ka tareeqa (Testing)

1. Python 3.10+ installed honi chahiye.
2. Terminal khol kar is folder mein jayein:
   ```
   cd pptx_generator
   ```
3. (Recommended) Virtual environment banayein:
   ```
   python3 -m venv venv
   source venv/bin/activate      # Windows: venv\Scripts\activate
   ```
4. Dependencies install karein:
   ```
   pip install -r requirements.txt
   ```
5. App chalayein:
   ```
   python3 app.py
   ```
6. Browser mein kholein: **http://127.0.0.1:5000**

Ab aap category add kar sakte hain, images upload kar sakte hain, aur
"Download PPTX" button se presentation download kar sakte hain.

## Render par Free Deploy karna

1. Is poore folder ko GitHub repository mein push karein.
2. [render.com](https://render.com) par account banayein (free).
3. **New +** → **Web Service** → apni GitHub repo select karein.
4. Settings:
   - **Environment:** Python 3
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `gunicorn app:app`
   - **Instance Type:** Free
5. **Create Web Service** par click karein — kuch minute mein live ho jayegi.

### Zaroori note (Free tier)
Render ka free tier har deploy/restart par disk ko reset kar deta hay —
matlab uploaded images aur categories ka data restart hone par delete ho
sakta hai. Testing/daily-use ke liye theek hai, lekin agar aap chahte hain
data hamesha mehfooz rahe, to Render ka **free "Disk"** add karke
`data/` aur `static/uploads/` folders ko us disk par mount karna hoga
(Render dashboard → Disks). Ye step baad mein bhi ho sakta hai.

## Design badalna ho to
Website ke "Upload Images" panel mein neeche "design template badalne" ka
link hai — wahan se apni khud ki background/header image (blank template)
upload kar sakte hain, jo sab slides par apply ho jayegi.

## PDF download (zaroori server requirement)
"Download PDF" button PPTX ko PDF mein convert karne ke liye **LibreOffice**
use karta hai (server par `soffice` command hona chahiye). Local machine par
agar LibreOffice already installed hai to kuch karne ki zaroorat nahi.

Render par deploy karte waqt, chunke Render ka standard Python environment
LibreOffice ke sath nahi aata, isliye Dockerfile use karna hoga taake
LibreOffice install ho sake. Neeche jaisa ek `Dockerfile` project mein add
kar sakte hain:

```
FROM python:3.11-slim
RUN apt-get update && apt-get install -y libreoffice --no-install-recommends && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
CMD ["gunicorn", "app:app", "--timeout", "120", "--workers", "2"]
```
Phir Render pe naya Web Service banate waqt "Environment" ko **Docker**
select karein (Python ki jagah) — baaki steps wahi rahenge (env vars,
persistent disk, waghera).

## Admin Panel
Admin panel ab website ke top bar par nazar nahi aata (jaan-boojh kar
chupaya gaya hai) — seedha `/admin` URL type karke access karein.

## Project Structure
```
app.py              -> Flask backend (routes)
pptx_builder.py      -> PPTX banane ka engine (python-pptx)
storage.py           -> Simple JSON file storage (categories + slides)
templates/index.html -> Main page
static/style.css     -> Design
static/script.js     -> Frontend logic
assets/               -> Background template image
data/state.json       -> Aapka data (auto-generate hota hai)
```
