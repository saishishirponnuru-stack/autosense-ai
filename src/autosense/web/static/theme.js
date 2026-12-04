try { const theme=localStorage.getItem('autosense-appearance'); if(theme==='dark'||theme==='light')document.documentElement.dataset.theme=theme; } catch { /* System appearance remains usable. */ }
