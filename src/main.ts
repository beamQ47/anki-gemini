/**
 * Main entry point for the Vite build.
 * Imports and initializes all modules.
 */

import './runtime';
import './auth';
import './model';
import './decks';
import './chat';
import './app';

// Re-export for backward compatibility with existing HTML scripts
export * from './runtime';
export * from './auth';
export * from './model';
export * from './decks';
export * from './chat';
export * from './app';