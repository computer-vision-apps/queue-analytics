import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import { ContentProvider } from './content/ContentProvider';
import './styles/tokens.css';
import './styles/base.css';
import './styles/workspace.css';

const root = document.getElementById('root');
if (root) createRoot(root).render(<StrictMode><ContentProvider><App /></ContentProvider></StrictMode>);
