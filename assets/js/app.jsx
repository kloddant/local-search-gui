const { useState, useEffect } = React;

function same_type_int(val) { return parseInt(val, 10) || 4; }

function GlobalConfigView({ globalConfig, onSave, onBack }) {
	const [cfg, setCfg] = useState(globalConfig);

	function saveGlobal() {
		window.pywebview.api.update_global_config(cfg).then(function() {
			alert("Global settings saved!");
			onBack();
		});
	}

	return (
		<div className="container">
			<button className="btn-back" onClick={onBack}>← Back to Home</button>
			<h2 className="title">Global Settings</h2>
			<div className="config-form">
				<div className="form-group">
					<label>Model Name (e.g. all-MiniLM-L6-v2):</label>
					<input 
						type="text" 
						className="text-input"
						value={cfg.model_name} 
						onChange={function(e) { setCfg({...cfg, model_name: e.target.value}); }} 
					/>
				</div>
				<div className="form-group">
					<label>Model Path (Absolute path to local folder):</label>
					<input 
						type="text" 
						className="text-input"
						value={cfg.model_path} 
						onChange={function(e) { setCfg({...cfg, model_path: e.target.value}); }} 
					/>
				</div>
				<div className="form-group">
					<label>Processing Threads:</label>
					<input 
						type="number" 
						className="text-input"
						value={cfg.threads} 
						onChange={function(e) { setCfg({...cfg, threads: same_type_int(e.target.value)}); }} 
					/>
				</div>
				<div className="form-group">
					<label>Search Results Limit:</label>
					<input 
						type="number" 
						className="text-input"
						value={cfg.search_results_limit || 10} 
						onChange={function(e) { 
							setCfg({...cfg, search_results_limit: same_type_int(e.target.value)}); 
						}} 
					/>
				</div>
				<button className="btn-primary" onClick={saveGlobal}>Save Global Settings</button>
			</div>
		</div>
	);
}


function ConfigView({ selectedIndex, onSave, onBack }) {
	const [cfg, setCfg] = useState(selectedIndex);

	function saveConfig() {
		window.pywebview.api.update_config(selectedIndex.id, cfg).then(function() {
			alert("Configuration saved!");
			onBack();
		});
	}

	return (
		<div className="container">
			<button className="btn-back" onClick={onBack}>← Back</button>
			<h2 className="title">Configure Index</h2>
			<div className="config-form">
				<div className="form-group">
					<label>Configuration (JSON):</label>
					<textarea 
						style={{ height: '400px', fontFamily: 'monospace' }}
						placeholder='{ "directories": [], "exclusions": [], "extensions": [] }'
						value={JSON.stringify(cfg, null, 2)} 
						onChange={function(e) { 
							try { 
								const parsed = JSON.parse(e.target.value);
								if (typeof parsed === 'object' && parsed !== null) {
									setCfg(parsed);
								}
							} catch(err) {
							}
						}} 
					/>
					<p style={{ fontSize: '12px', color: '#718096', marginTop: '8px' }}>
						Edit the JSON above to change directories, exclusions, or extensions.
					</p>
				</div>
				<button className="btn-primary" onClick={saveConfig}>Save Changes</button>
			</div>
		</div>
	);
}

function SearchInputView({ selectedIndex, onSearch, onBack }) {
	const [query, setQuery] = useState('');

	return (
		<div className="container">
			<button className="btn-back" onClick={onBack}>← Back to Menu</button>
			<h2 className="title">Search {selectedIndex.name}</h2>
			<div className="search-box">
				<input 
					type="text" 
					placeholder="Enter search terms..." 
					value={query}
					onChange={function(e) { setQuery(e.target.value); }}
					onKeyPress={function(e) {
						if (e.key === 'Enter') onSearch(query);
					}}
				/>
				<button className="btn-primary" onClick={function() { onSearch(query); }}>Search</button>
			</div>
		</div>
	);
}

function App() {
	const [indices, setIndices] = useState([]);
	const [selectedId, setSelectedId] = useState(null);
	const [view, setView] = useState('list');
	const [history, setHistory] = useState([]);
	const [currentResults, setCurrentResults] = useState([]);
	const [progress, setProgress] = useState('');
	const [isIndexing, setIsIndexing] = useState(false);
	const [readmeContent, setReadmeContent] = useState('');
	const [globalConfig, setGlobalConfig] = useState({});

	const selectedIndex = indices.find(idx => idx.id === selectedId) || null;

	// --- Type Assertion Helper ---
	function assertType(value, expectedType, label) {
		const actualType = typeof value;
		if (expectedType === 'array') {
			console.assert(Array.isArray(value), `${label} expected Array, got ${actualType}`);
		} else {
			console.assert(actualType === expectedType, `${label} expected ${expectedType}, got ${actualType}`);
		}
	}

	// --- Shared Data Fetching ---
	function loadIndices() {
		function pollApi() {
			if (window.pywebview && window.pywebview.api) {
				if (typeof window.pywebview.api.get_indices === 'function') {
					window.pywebview.api.get_indices().then(function(data) {
						assertType(data, 'array', 'get_indices return');
						setIndices(data);
					});
				} else {
					setTimeout(pollApi, 100);
				}
			} else {
				setTimeout(pollApi, 100);
			}
		}
		pollApi();
	}

	useEffect(function onMount() {
		loadIndices();
		window.refreshIndices = refreshIndices;
	}, []);

	function handleCreateNew() {
		const name = prompt("Enter index name:");
		if (!name) return;
		const dirsStr = prompt("Enter directories (comma separated):");
		if (!dirsStr) return;
		
		const directories = dirsStr.split(',').map(function(s) { return s.trim(); });
		
		// Parameter assertions
		assertType(name, 'string', 'create_index name');
		assertType(directories, 'array', 'create_index directories');

		window.pywebview.api.create_index(name, directories).then(function(result) {
			assertType(result, 'boolean', 'create_index return');
			loadIndices();
		});
	}

	function handleSelectIndex(index) {
		setSelectedId(index.id);
		setView('menu');
		fetchHistory(index.id);
	}

	function loadHistory() {
		setView('history');
	}

	function fetchHistory(indexId) {
		const id = indexId || (selectedIndex ? selectedIndex.id : null);
		if (!id) return;

		window.pywebview.api.get_search_history(id).then(function(data) {
			setHistory(data);
		});
	}

	function loadReadme() {
		window.pywebview.api.get_readme().then(function(html) {
			setReadmeContent(html);
			setView('readme');
		});
	}

	function performSearch(query) {
		assertType(query, 'string', 'search_index query');

		window.pywebview.api.search_index(selectedIndex.id, query).then(function(results) {
			assertType(results, 'array', 'search_index return');
			setCurrentResults(results);
			fetchHistory(selectedIndex.id); // Refresh history state after search
			setView('results');
		});
	}

	window.updateIndexingProgress = function(msg) {
		setProgress(msg);
	};
	window.setIndexingComplete = function() {
		setIsIndexing(false);
		setProgress('Indexing Complete!');
	};

	function renderList() {
		return (
			<div className="container">
				<h1 className="title">Local Semantic Search</h1>
				<table className="index-table">
					<thead>
						<tr>
							<th>Index Name</th>
							<th>Size</th>
							<th>Entries</th>
							<th>Last Generated</th>
							<th>Action</th>
						</tr>
					</thead>
					<tbody>
						{indices.map(function(idx) {
							return (
								<tr key={idx.id} onClick={function() { handleSelectIndex(idx); }}>
									<td>{idx.name}</td>
									<td>{idx.index_size ? idx.index_size : '0.00'}</td>
									<td>{idx.entry_count?.toLocaleString() || 0}</td>
									<td>{idx.last_generated || 'Not yet indexed'}</td>
									<td>
										<span className="link-text">Open</span>
										<span className="link-text" style={{ color: '#e53e3e', marginLeft: '15px' }} onClick={function(e) {e.stopPropagation(); handleDeleteIndex(idx);}}>Delete</span>
									</td>
								</tr>
							);
						})}
					</tbody>
				</table>
				<button className="btn-primary" onClick={handleCreateNew}>+ Create New Index</button>
				<footer className="app-footer">
					<div className="footer-link" onClick={loadReadme}>📖 Readme</div>
					<div className="footer-link" onClick={function() { 
						window.pywebview.api.get_global_config().then(function(data) {
							setGlobalConfig(data);
							setView('global_config');
						});
					}}>⚙️ Global Settings</div>
					<div className="footer-link" onClick={function() {
						window.pywebview.api.download_model_to_downloads().then(function(msg) {
							alert(msg);
						});
					}}>⬇️ Download Model</div>
				</footer>
			</div>
		);
	}

	function renderMenu() {
		return (
			<div className="container">
				<button className="btn-back" onClick={function() { setView('list'); }}>← Back to Indices</button>
				<h2 className="title">Index: {selectedIndex.name}</h2>
				
				{/* Display Last Generated Timestamp */}
				<div className="timestamp-info">
					Last Generated: {selectedIndex.last_generated || 'Never'} | Size: {selectedIndex.index_size ? selectedIndex.index_size : '0.00'} | Entries: {selectedIndex.entry_count?.toLocaleString() || 0}
				</div>

				<nav className="nav-menu">
					{selectedIndex.is_indexed && (
						<div className="nav-item" onClick={function() { setView('search_input'); }}>🔍 Search</div>
					)}
					<div className="nav-item" onClick={function() { setView('config'); }}>⚙️ Configuration</div>
					{history && history.length > 0 && (
						<div className="nav-item" onClick={loadHistory}>📜 Search History</div>
					)}
					<div className="nav-item" onClick={function() { 
						setIsIndexing(true);
						window.pywebview.api.regenerate_index(selectedIndex.id);
					}}>♻️ Regenerate Index</div>
				</nav>
				{isIndexing && <div className="progress-overlay">{progress}</div>}
			</div>
		);
	}

	function renderConfig() {
		return <ConfigView 
			selectedIndex={selectedIndex} 
			onBack={function() { setView('menu'); }} 
		/>;
	}

	function renderHistory() {
		return (
			<div className="container">
				<button className="btn-back" onClick={function() { setView('menu'); }}>← Back</button>
				<button className="btn-primary" style={{ backgroundColor: '#e53e3e' }} onClick={handleClearHistory}>Clear History</button>
				<h2 className="title">Search History</h2>
				<div className="history-list">
					{history.map(function(item, i) {
						return (
							<div key={i} className="history-item" onClick={function() { 
									setCurrentResults(item.results);
									setView('results');
								}}>
								<span className="query-text">{item.query}</span>
								<span className="timestamp">{item.timestamp}</span>
							</div>
						);
					})}
				</div>
			</div>
		);
	}

	function renderResults() {
		return (
			<div className="container">
				<button className="btn-back" onClick={function() { setView('history'); }}>← Back to History</button>
				<h2 className="title">Results</h2>
				<div className="results-list">
					{currentResults.map(function(res, i) {
						return (
							<div key={i} className="result-item">
								<div className="result-main">
									<span className="result-path">{res.path}</span>
									<span className="result-score">Dist: {res.score ? res.score.toFixed(3) : ''}</span>
								</div>
								<div className="result-actions" style={{ display: 'flex', gap: '10px', marginLeft: '15px' }}>
									<span className="action-btn" title="Open Folder" onClick={function() { window.pywebview.api.open_file_location(res.path); }}>📁</span>
									<span className="action-btn" title="Copy Path" onClick={function() { window.pywebview.api.copy_to_clipboard(res.path); }}>📋</span>
								</div>
							</div>
						);
					})}
				</div>
			</div>
		);
	}

	function renderSearchInput() {
		const [query, setQuery] = useState('');

		return (
			<div className="container">
				<button className="btn-back" onClick={function() { setView('menu'); }}>← Back to Menu</button>
				<h2 className="title">Search {selectedIndex.name}</h2>
				<div className="search-box">
					<input 
						type="text" 
						placeholder="Enter search terms..." 
						value={query}
						onChange={function(e) { setQuery(e.target.value); }}
						onKeyPress={function(e) {
							if (e.key === 'Enter') performSearch(query);
						}}
					/>
					<button className="btn-primary" onClick={function() { performSearch(query); }}>Search</button>
				</div>
			</div>
		);
	}

	function renderReadme() {
		return (
			<div className="container">
				<button className="btn-back" onClick={function() { setView('list'); }}>← Back to Home</button>
				<div className="markdown-body" dangerouslySetInnerHTML={{ __html: readmeContent }}></div>
			</div>
		);
	}

	function refreshIndices() {
		window.pywebview.api.get_indices().then(function(data) {
			setIndices(data);
		});
	}

	function handleDeleteIndex(index) {
		if (confirm(`Are you sure you want to delete the index "${index.name}"? This cannot be undone.`)) {
			window.pywebview.api.delete_index(index.id).then(function(success) {
				if (success) {
					alert("Index deleted successfully.");
					loadIndices();
				} else {
					alert("Error deleting index.");
				}
			});
		}
	}

	function handleClearHistory() {
		if (confirm("Are you sure you want to clear all search history for this index?")) {
			window.pywebview.api.clear_history(selectedIndex.id).then(function(success) {
				if (success) {
					alert("History cleared.");
					fetchHistory(selectedIndex.id);
					setView('menu');
				} else {
					alert("Error clearing history.");
				}
			});
		}
	}

	return (
		<div className="app-shell">
			{view === 'list' && renderList()}
			{view === 'readme' && renderReadme()}
			{view === 'menu' && renderMenu()}
			{view === 'search_input' && <SearchInputView 
				selectedIndex={selectedIndex} 
				onSearch={performSearch} 
				onBack={function() { setView('menu'); }} 
			/>}
			{view === 'config' && renderConfig()}
			{view === 'history' && renderHistory()}
			{view === 'results' && renderResults()}
			{view === 'global_config' && <GlobalConfigView 
				globalConfig={globalConfig} 
				onSave={function() { setView('list'); }} 
				onBack={function() { setView('list'); }} 
			/>}
		</div>
	);

}

const container = document.querySelectorAll('main')[0];

if (ReactDOM.createRoot) {
	// React 18+ logic
	const root = ReactDOM.createRoot(container);
	root.render(<App />);
} else {
	// React 17 or older fallback
	ReactDOM.render(<App />, container);
}
