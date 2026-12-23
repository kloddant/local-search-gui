# 🔍 Local Semantic Search

Local Semantic Search is a privacy-focused desktop application that allows you to search through your local files using **meaning** rather than just keywords. 

Unlike traditional search (which looks for exact words), semantic search understands the context of your query. For example, searching for *"financial reports"* will find documents containing "revenue," "profit," or "balance sheet," even if the word "financial" never appears.

---

## 👤 User Guide (Non-Developers)

### 🚀 Getting Started
1. **Launch the App**: Run the application executable.
2. **Create an Index**: 
   - Click **"+ Create New Index"**.
   - Give your index a name (e.g., "Work Documents" or "Coding Notes").
   - Enter the folders you want to search, separated by commas (e.g., `C:/Users/Name/Documents, D:/Projects`).
3. **Build the Index**: 
   - Select your new index from the home table and click **"Regenerate Index"**.
   - The app will read your files and create a "mathematical map" (vector index) of their meaning. This may take a few minutes depending on the number of files.
4. **Search**: 
   - Once indexed, click **"Search"**.
   - Type a natural language question or a concept.
   - The app will return the files most relevant to your query, sorted by similarity.

### ⚙️ Key Features
- **Global Settings**: Change the AI model used for searching to balance speed vs. accuracy.
- **Search History**: Your previous queries are saved per index, allowing you to quickly revisit past searches.
- **Privacy First**: Everything happens on your machine. Your files are never uploaded to the cloud.

---

## 🛠️ Developer Guide

### 🏗️ Architecture
This application uses a **Python backend** and a **React frontend**, bridged via `pywebview`.

- **Backend (`search.py`)**:
  - **Embedding Model**: Uses `sentence-transformers` to convert text into high-dimensional vectors.
  - **Vector Database**: Uses `FAISS` (Facebook AI Similarity Search) for lightning-fast nearest-neighbor lookups.
  - **Metadata**: Uses `SQLite` to map vector IDs back to actual file paths and store search history.
  - **File Watching**: Built-in support for indexing specific file extensions and excluding noise folders (like `.git` or `node_modules`).

- **Frontend (`app.jsx`)**:
  - A lightweight React application that communicates with the Python API through a `window.pywebview.api` bridge.

### 📦 Installation & Setup
1. **Install Dependencies**:
   ```bash
   pip install -r requirements.txt
   ```
2. **Run in Dev Mode**:
   ```bash
   python search.py --debug
   ```

### 🛠️ Packaging as an Executable
To distribute the application as a single `.exe` file on Windows, use **PyInstaller**.

1. **Install PyInstaller**:
   ```bash
   pip install pyinstaller
   ```
2. **Build the Executable**:
   Run the following command from the project root. This bundles the Python logic and the frontend assets into a single file and suppresses the console window.
   ```bash
   pyinstaller --noconsole --onefile --collect-all kernels --add-data "index.html;." --add-data "assets;assets" --add-data "readme.md;." search.py
   ```
3. **Locate the App**:
   The resulting executable will be found in the `dist/` folder.

### 📂 Project Structure
- `search.py`: Core logic for indexing, searching, and API management.
- `index.html`: The entry point for the frontend.
- `assets/js/app.jsx`: The React UI logic.
- `assets/css/style.css`: Application styling.

### 🚀 Extending the App
- **Adding File Support**: Modify the `extensions` list in `Search.create_index` to support new file types.
- **Improving Accuracy**: Update the `model_name` in Global Settings to a larger, more powerful transformer model from HuggingFace.
- **Performance**: Adjust `OMP_NUM_THREADS` and `MKL_NUM_THREADS` in `search.py` to optimize for your specific CPU.
