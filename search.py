import os, sys, sqlite3, json5 as json, faiss, psutil, threading, hashlib, argparse, webview, datetime, markdown, platform, subprocess, pyperclip, shutil
from typing import Type
from concurrent.futures import ThreadPoolExecutor, as_completed
from sentence_transformers import SentenceTransformer
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler 

os.environ["OMP_NUM_THREADS"] = "4"
os.environ["MKL_NUM_THREADS"] = "4"
os.environ["TOKENIZERS_PARALLELISM"] = "false"


class SearchResult:
	def __init__(self, path: str, score: float):
		self.path = path
		self.score = score

	def to_dict(self) -> dict:
		return {
			"path": self.path,
			"score": self.score,
		}

class SearchQuery:
	def __init__(self, query_text: str, results: list[SearchResult] = None):
		self.query_text = query_text
		self.timestamp = datetime.datetime.now().isoformat()
		self.results = results or []

	def to_dict(self) -> dict:
		return {
			"query": self.query_text,
			"timestamp": self.timestamp,
			"results": [r.to_dict() for r in self.results],
		}

class SearchWindow:
	""" Wrapper for the pywebview window to provide a clean UI API """
	def __init__(self, window_instance):
		self._window = window_instance

	def notify_progress(self, message: str) -> None:
		""" Sends a progress update to the React frontend """
		self._window.evaluate_js("updateIndexingProgress('{0}')".format(message))

	def notify_complete(self) -> None:
		""" Notifies the React frontend that indexing is finished """
		self._window.evaluate_js("setIndexingComplete()")

class SearchIndex:

	def __init__(self, index_id: str, config: dict):
		self.index_id = index_id
		self.config = config
		self.base_dir = os.path.join(Search.INDICES_DIR, index_id)
		os.makedirs(self.base_dir, exist_ok=True)
		
		self.db_path = os.path.join(self.base_dir, "metadata.db")
		self.index_path = os.path.join(self.base_dir, "vector.index")
		self._model = None
		
		cpu_count = psutil.cpu_count(logical=True) or 4
		ram_gb = psutil.virtual_memory().total / (1024**3)
		self.max_workers = max(1, cpu_count // 2)
		self.batch_size = min(int(round(ram_gb) * 4), 128)

	def get_model(self) -> SentenceTransformer:
		if self._model is not None:
			return self._model
		
		# Priority: Index Config -> Global Config -> Default
		global_cfg = Search().get_global_config() # Quick access to global defaults
		
		model_name = self.config.get("model_name") or global_cfg.get("model_name", "all-MiniLM-L6-v2")
		model_path = self.config.get("model_path") or global_cfg.get("model_path", "")
		
		if model_path and os.path.isdir(model_path):
			self._model = SentenceTransformer(model_path)
		else:
			self._model = SentenceTransformer(model_name)
			cache_path = os.path.join(self.base_dir, "model_cache")
			self._model.save(cache_path)
			
		return self._model

	def _get_text_content(self, file_path: str) -> str | None:
		ext = os.path.splitext(file_path)[1].lower().lstrip('.')
		if ext not in self.config.get("extensions", []):
			return None
			
		try:
			with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
				return f.read()
		except (OSError, UnicodeDecodeError):
			return None

	def _process_file(self, file_path: str) -> list[tuple[str, str]]:
		filename = os.path.basename(file_path)
		content = self._get_text_content(file_path)
		chunks = []
		
		if content:
			text_chunks = [content[i:i+1000] for i in range(0, len(content), 800)]
			for c in text_chunks:
				chunks.append(("File: {0} | {1}".format(filename, c), file_path))
		else:
			chunks.append(("File: {0}".format(filename), file_path))
			
		return chunks

	def _ensure_schema(self, conn: sqlite3.Connection) -> None:
		""" Ensures that the required tables exist in the database """
		conn.execute("CREATE TABLE IF NOT EXISTS mappings (vector_id INTEGER, path TEXT)")
		# FIXED: Added the missing 'CREATE' keyword below
		conn.execute("CREATE TABLE IF NOT EXISTS history (query TEXT, results TEXT, timestamp TEXT)")
		conn.commit()

	def index_files(self, progress_callback=None) -> None:
		conn = sqlite3.connect(self.db_path)
		self._ensure_schema(conn)
		
		index = faiss.IndexFlatL2(384)
		
		exclusions = self.config.get("exclusions", [])
		all_files = []
		
		for directory in self.config.get("directories", []):
			if not os.path.exists(directory):
				continue
			for root, dirs, files in os.walk(directory):
				dirs[:] = [d for d in dirs if d not in exclusions]
				for file in files:
					if file in exclusions:
						continue
					all_files.append(os.path.join(root, file))
		
		total_files = len(all_files)
		all_chunks = []
		
		with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
			futures = {executor.submit(self._process_file, f): f for f in all_files}
			for i, future in enumerate(as_completed(futures), 1):
				all_chunks.extend(future.result())
				if progress_callback and i % 10 == 0:
					progress_callback("Indexing files... {0}/{1}".format(i, total_files))
		
		total_chunks = len(all_chunks)
		model = self.get_model()
		
		for i in range(0, total_chunks, self.batch_size):
			batch = all_chunks[i : i + self.batch_size]
			texts, paths = zip(*batch)
			
			vectors = model.encode(texts, batch_size=self.batch_size).astype('float32')
			index.add(vectors)
			
			mappings = [(index.ntotal - len(paths) + j, p) for j, p in enumerate(paths)]
			conn.executemany("INSERT INTO mappings (vector_id, path) VALUES (?, ?)", mappings)
			conn.commit()
			
			if progress_callback:
				progress_callback("Encoding vectors... {0}/{1} batches".format((i//self.batch_size)+1, (total_chunks//self.batch_size)+1))

		faiss.write_index(index, self.index_path)
		conn.close()

	def search(self, query_text: str, limit: int = 100) -> list[SearchResult]:
		if not os.path.exists(self.index_path):
			return []
			
		index = faiss.read_index(self.index_path)
		conn = sqlite3.connect(self.db_path)
		self._ensure_schema(conn)
		
		query_vector = self.get_model().encode([query_text]).astype('float32')
		distances, indices = index.search(query_vector, k=limit * 10)
		
		seen_paths = set()
		results = []
		
		for idx in indices[0]:
			if idx == -1:
				continue
			res = conn.execute("SELECT path FROM mappings WHERE vector_id = ?", (int(idx),)).fetchone()
			if res:
				path = res[0]
				if path not in seen_paths:
					seen_paths.add(path)
					results.append(SearchResult(path, float(distances[0][indices[0].tolist().index(idx)])))
			if len(results) >= limit:
				break
		
		conn.close()
		return results

	def save_query_history(self, query: SearchQuery) -> None:
		conn = sqlite3.connect(self.db_path)
		self._ensure_schema(conn)
		conn.execute("INSERT INTO history (query, results, timestamp) VALUES (?, ?, ?)", 
					(query.query_text, json.dumps([r.to_dict() for r in query.results]), query.timestamp))
		conn.commit()
		conn.close()

	def get_history(self) -> list[SearchQuery]:
		conn = sqlite3.connect(self.db_path)
		self._ensure_schema(conn)
		cursor = conn.execute("SELECT query, results, timestamp FROM history ORDER BY timestamp DESC")
		rows = cursor.fetchall()
		conn.close()
		
		history = []
		for r in rows:
			res_data = json.loads(r[1])
			results = [SearchResult(rd["path"], rd["score"]) for rd in res_data]
			query = SearchQuery(r[0], results)
			query.timestamp = r[2]
			history.append(query)
		return history

	def is_indexed(self) -> bool:
		return os.path.exists(self.index_path)

	def get_last_generated(self) -> str | None:
		if not self.is_indexed():
			return None
		
		mtime = os.path.getmtime(self.index_path)
		return datetime.datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M:%S")

	def get_index_size(self) -> str:
		""" Returns the size of the vector index in a human-readable format """
		if not self.is_indexed():
			return "0 B"
		try:
			size = float(os.path.getsize(self.index_path))
			for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
				if size < 1024.0:
					return f"{size:.2f} {unit}"
				size /= 1024.0
			return f"{size:.2f} PB"
		except OSError:
			return "0 B"

	def get_entry_count(self) -> int:
		if not self.is_indexed():
			return 0
		try:
			conn = sqlite3.connect(self.db_path)
			count = conn.execute("SELECT COUNT(*) FROM mappings").fetchone()[0]
			conn.close()
			return count
		except Exception:
			return 0


class Search:

	APP_DATA_DIR = os.path.join(os.path.expanduser("~"), ".semsearch")
	GLOBAL_CONFIG_FILE = os.path.join(APP_DATA_DIR, "global_config.json")
	CONFIG_FILE = os.path.join(APP_DATA_DIR, "config.json")
	INDICES_DIR = os.path.join(APP_DATA_DIR, "indices")

	def __init__(self, args=None):
		self.args = args
		self.config_data = self._load_config()
		self.indices_cache: dict[str, SearchIndex] = {}
		self.window = None

	def _load_config(self) -> dict:
		config_path = Search.CONFIG_FILE
		if self.args and self.args.config:
			config_path = self.args.config
			
		if not os.path.exists(config_path):
			return {}
		with open(config_path, 'r', encoding='utf-8') as f:
			return json.load(f)

	def _save_config(self) -> None:
		with open(Search.CONFIG_FILE, 'w', encoding='utf-8') as f:
			json.dump(self.config_data, f, indent=1)

	def _get_index(self, index_id: str) -> SearchIndex | None:
		if index_id in self.indices_cache:
			return self.indices_cache[index_id]
			
		config = self.config_data.get(index_id)
		if not config:
			return None
			
		idx = SearchIndex(index_id, config)
		self.indices_cache[index_id] = idx
		return idx

	def get_indices(self) -> list[dict]:
		indices_list = []
		for index_id, config in self.config_data.items():
			idx = self._get_index(index_id)
			# CRITICAL: We merge the static config with the real-time status of the index file
			indices_list.append({
				"id": index_id, 
				**config, 
				"is_indexed": idx.is_indexed() if idx else False,
				"last_generated": idx.get_last_generated() if idx else None,
				"index_size": idx.get_index_size() if idx else "0 B",
				"entry_count": idx.get_entry_count() if idx else 0
			})
		
		# Alphabetize the home table by index name
		indices_list.sort(key=lambda x: x.get('name', '').lower())
		return indices_list

	def create_index(self, name: str, directories: list) -> bool:
		index_id = hashlib.md5(name.encode()).hexdigest()[:8]
		config = {
			"name": name,
			"directories": directories,
			"exclusions": [
				".git", "node_modules", "venv", ".venv", "__pycache__", "vendor", "dist", "build", "out", "bin", "obj", "target", ".idea", ".vscode", ".svn", ".hg", ".tox", ".pytest_cache", "packages", "temp", "tmp"
			],
			"extensions": [
				"txt", "md", "py", "js", "ts", "tsx", "jsx", "html", "css", "scss", "json", "yaml", "yml", "xml", "toml", "ini", "conf", "cfg", "env", "sh", "bat", "cmd", "ps1", "c", "cpp", "h", "hpp", "cs", "java", "kt", "scala", "rs", "go", "swift", "rb", "php", "pl", "log", "tex", "rst"
			],
			"model_name": "all-MiniLM-L6-v2",
		}
		self.config_data[index_id] = config
		self._save_config()
		return True

	def delete_index(self, index_id: str) -> bool:
		""" Permanently deletes an index and all its associated data """
		if index_id not in self.config_data:
			return False
		
		# 1. Remove from configuration
		del self.config_data[index_id]
		self._save_config()
		
		# 2. Remove from memory cache
		if index_id in self.indices_cache:
			del self.indices_cache[index_id]
			
		# 3. Delete the physical index directory (db and vector files)
		index_dir = os.path.join(Search.INDICES_DIR, index_id)
		if os.path.exists(index_dir):
			import shutil
			shutil.rmtree(index_dir)
			
		return True

	def clear_history(self, index_id: str) -> bool:
		""" Clears all search history for a specific index """
		idx = self._get_index(index_id)
		if not idx:
			return False
		
		try:
			conn = sqlite3.connect(idx.db_path)
			conn.execute("DELETE FROM history")
			conn.commit()
			conn.close()
			return True
		except Exception:
			return False

	def update_config(self, index_id: str, config: dict) -> bool:
		self.config_data[index_id] = config
		self._save_config()
		if index_id in self.indices_cache:
			del self.indices_cache[index_id]
		return True

	def regenerate_index(self, index_id: str) -> None:
		idx = self._get_index(index_id)
		if not idx or not self.window:
			return
			
		def run():
			idx.index_files(lambda msg: self.window.notify_progress(msg))
			self.window.notify_complete()
			# TRIGGER: Tell the frontend to refresh the index list to update the timestamp
			self.window._window.evaluate_js("window.refreshIndices()")
			
		threading.Thread(target=run, daemon=True).start()

	def search_index(self, index_id: str, query_text: str) -> list[dict]:
		idx = self._get_index(index_id)
		if not idx:
			return []

		global_cfg = self.get_global_config()
		limit = global_cfg.get("search_results_limit", 10)
			
		results = idx.search(query_text, limit=limit)
		query = SearchQuery(query_text, results)
		idx.save_query_history(query)
		
		return [r.to_dict() for r in results]

	def get_search_history(self, index_id: str) -> list[dict]:
		idx = self._get_index(index_id)
		if not idx:
			return []
			
		history = idx.get_history()
		return [q.to_dict() for q in history]

	@staticmethod
	def get_resource_path(relative_path: str) -> str:
		""" Get absolute path to resource, works for dev and for PyInstaller """
		try:
			base_path = sys._MEIPASS
		except Exception:
			base_path = os.path.abspath(".")
		return os.path.join(base_path, relative_path)

	def get_readme(self) -> str:
		""" Reads the project readme.md and converts it to HTML """
		readme_path = os.path.join(os.path.dirname(__file__), "readme.md")
		
		if not os.path.exists(readme_path):
			return "<h1>Readme not found</h1><p>The readme.md file was not found in the project root.</p>"
			
		try:
			with open(readme_path, 'r', encoding='utf-8') as f:
				content = f.read()
				return markdown.markdown(content)
		except Exception as e:
			return f"<h1>Error loading readme</h1><p>{str(e)}</p>"

	def get_global_config(self) -> dict:
		""" Retrieves the global application settings """
		if not os.path.exists(self.GLOBAL_CONFIG_FILE):
			return {
				"model_name": "all-MiniLM-L6-v2",
				"model_path": "",
				"threads": 4,
				"search_results_limit": 10,
			}
		with open(self.GLOBAL_CONFIG_FILE, 'r', encoding='utf-8') as f:
			return json.load(f)

	def update_global_config(self, config: dict) -> bool:
		""" Saves the global application settings """
		with open(self.GLOBAL_CONFIG_FILE, 'w', encoding='utf-8') as f:
			json.dump(config, f, indent=1)
		return True

	def download_model_to_downloads(self) -> str:
		""" Downloads the current model to the user's Downloads folder """
		downloads_path = os.path.join(os.path.expanduser("~"), "Downloads", "semsearch_model")
		
		# Ensure the folder is clean
		if os.path.exists(downloads_path):
			import shutil
			shutil.rmtree(downloads_path)
			
		try:
			model = SentenceTransformer(self._get_active_model_name())
			model.save(downloads_path)
			return f"Model successfully saved to: {downloads_path}"
		except Exception as e:
			return f"Error downloading model: {str(e)}"

	def _get_active_model_name(self) -> str:
		""" Determines the model name based on global config """
		g_cfg = self.get_global_config()
		return g_cfg.get("model_name", "all-MiniLM-L6-v2")

	def open_file_location(self, path: str) -> bool:
		""" Opens the OS file explorer and selects the file """
		try:
			if platform.system() == "Windows":
				subprocess.run(['explorer', '/select,', path], check=True)
			elif platform.system() == "Darwin": # macOS
				subprocess.run(['open', '-R', path], check=True)
			else: # Linux
				# xdg-open usually opens the file; we open the directory instead
				subprocess.run(['xdg-open', os.path.dirname(path)], check=True)
			return True
		except Exception as e:
			print(f"Error opening file location: {e}")
			return False
			
	def copy_to_clipboard(self, text: str) -> bool:
		""" Copies the provided text to the system clipboard """
		try:
			pyperclip.copy(text)
			return True
		except Exception as e:
			print(f"Error copying to clipboard: {e}")
			return False

	@classmethod
	def main(cls: Type['Search']) -> None:
		# 1. Handle CLI arguments inside the main entry point
		parser = argparse.ArgumentParser(description="Local Semantic Search Tool")
		parser.add_argument('--config', type=str, help="Path to a custom env.json config file")
		parser.add_argument('--debug', action='store_true', help="Enable pywebview debug mode")
		args = parser.parse_args()

		os.makedirs(cls.INDICES_DIR, exist_ok=True)

		# 2. Initialize the application with the parsed arguments
		search_api = cls(args)
		
		html_path = cls.get_resource_path("index.html")
		
		raw_window = webview.create_window(
			'Local Semantic Search', 
			html_path, 
			js_api=search_api,
			width=1000, 
			height=700
		)
		
		search_api.window = SearchWindow(raw_window)
		
		# 3. Start the app using the debug flag from argparse
		debug_mode = args.debug if args else False
		webview.start(debug=debug_mode)


if __name__ == '__main__':
	Search.main()