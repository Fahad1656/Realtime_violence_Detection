import 'dotenv/config';
import express, { json, text, urlencoded } from 'express';
import qrcode from 'qrcode-terminal';
import whatsappWeb from 'whatsapp-web.js';

import logger from './utils/logger.js';
import puppeteerConfig from './utils/puppeteer.config.js';
import routes from './routes/index.route.js';
import handleMessage from './services/command.service.js';
import { cleanup } from './utils/commands.js';

const { Client, LocalAuth } = whatsappWeb;
const { PORT = 3113, API_KEY } = process.env;

const waState = {
  status: 'booting',
  qr: null,
  connected: false,
  ready: false,
  connectedAt: null,
  user: null,
};

let serverStarted = false;
let serverInstance = null;

const startHttpServer = () => {
  if (serverStarted) return;
  serverStarted = true;
  serverInstance = app.listen(PORT, () =>
    logger.info(`Server running on port ${PORT}`),
  );

  serverInstance.on('error', (err) => {
    if (err.code === 'EADDRINUSE') {
      logger.warn(`Port ${PORT} is already in use, trying another port...`);
      serverInstance.listen(0);
    } else {
      logger.error(`Server error: ${err.message}`);
      throw err;
    }
  });
};

if (!API_KEY) {
  console.error('ERROR: API_KEY environment variable is required');
  process.exit(1);
}

const app = express();

app.use((req, res, next) => {
  res.setHeader('X-Content-Type-Options', 'nosniff');
  res.setHeader('X-Frame-Options', 'DENY');
  res.setHeader('X-XSS-Protection', '1; mode=block');
  next();
});

app.use(json({ limit: '50mb' }));
app.use(text());
app.use(urlencoded({ extended: true }));

// Lightweight status endpoint so backend can fetch QR/connection state early
app.get('/wa/status', (req, res) => {
  res.json({
    status: waState.status,
    qr: waState.qr,
    connected: waState.connected,
    ready: waState.ready,
    connectedAt: waState.connectedAt,
    user: waState.user,
  });
});

app.get('/wa/status', (req, res) => {
  res.json({
    status: waState.status,
    qr: waState.qr,
    connected: waState.connected,
    ready: waState.ready,
    connectedAt: waState.connectedAt,
    user: waState.user,
  });
});

const client = new Client({
  takeoverOnConflict: true,
  takeoverTimeoutMs: 10,
  puppeteer: puppeteerConfig,
  authStrategy: new LocalAuth({
    dataPath: 'session',
  }),
  authTimeoutMs: 60000, // Increase auth timeout for stability
});

const refreshStateFromClient = () => {
  if (!client?.info) return;
  waState.user = client.info?.pushname || client.info?.wid?._serialized || null;
};

const startServer = () => {
  logger.info('WhatsApp API is ready to use!');
};

client.on('qr', (qr) => {
  waState.status = 'qr';
  waState.qr = qr;
  waState.connected = false;
  waState.ready = false;
  waState.connectedAt = null;
  qrcode.generate(qr, { small: true });
});

client.on('loading_screen', (percent, message) => {
  waState.status = 'loading';
  logger.info(`Loading: ${percent}% - ${message}`);
});

client.on('auth_failure', () => {
  waState.status = 'auth_failure';
  waState.qr = null;
  waState.connected = false;
  waState.ready = false;
  logger.error('Authentication failure!');
});

client.on('disconnected', () => {
  waState.status = 'disconnected';
  waState.connected = false;
  waState.ready = false;
  waState.connectedAt = null;
  logger.warn('Client disconnected!');
});

client.on('authenticated', () => {
  waState.status = 'authenticated';
  waState.qr = null;
  refreshStateFromClient();
  logger.info('Client authenticated!');
});

client.on('ready', () => {
  waState.status = 'connected';
  waState.connected = true;
  waState.ready = true;
  waState.qr = null;
  refreshStateFromClient();
  waState.connectedAt = Date.now();
  startServer();
});
client.on('message', async (message) => {
  await handleMessage(message);
});

routes(app, client);
client.initialize();
// Start HTTP server immediately so /wa/status is reachable even before QR is shown
startHttpServer();

process.on('SIGINT', () => {
  logger.info('Received SIGINT, shutting down gracefully...');
  cleanup();
  process.exit(0);
});

process.on('SIGTERM', () => {
  logger.info('Received SIGTERM, shutting down gracefully...');
  cleanup();
  process.exit(0);
});

process.on('uncaughtException', (error) => {
  logger.error(`Uncaught Exception: ${error.message}`);
  logger.error(`Stack: ${error.stack}`);
  cleanup();
  process.exit(1);
});

process.on('unhandledRejection', (reason, promise) => {
  logger.error(`Unhandled Rejection at: ${promise}, reason: ${reason}`);
  cleanup();
  process.exit(1);
});
