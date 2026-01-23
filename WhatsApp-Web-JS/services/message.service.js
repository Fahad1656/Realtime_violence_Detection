import { readFileSync, existsSync } from 'node:fs';
import { basename } from 'node:path';
import whatsappWeb from 'whatsapp-web.js';
import logger from '../utils/logger.js';
import { getMimeType, isWhatsAppSupported } from '../utils/mimeTypes.js';

const { MessageMedia } = whatsappWeb;

async function sendMessage(client, id, options = {}) {
  const { message, files, filePaths } = options;

  try {
    const number = id.replace(/@c\.us$/, '');
    const wid = await client.getNumberId(number);
    if (!wid) {
      throw new Error(`Number not registered on WhatsApp: ${number}`);
    }

    const chatId = wid._serialized;
    const chat = await ensureChat(client, chatId);
    const chatName = chat?.name || chatId;

    if (filePaths?.length > 0) {
      // Add a small delay to ensure puppeteer page is fully ready
      await new Promise(resolve => setTimeout(resolve, 1000));
      return await sendFilesByPath(client, chatId, filePaths, message, chatName, chat);
    }

    if (files?.length > 0) {
      await new Promise(resolve => setTimeout(resolve, 1000));
      return await sendFilesByUpload(client, chatId, files, message, chatName, chat);
    }

    if (message) {
      const sentMessage = await safeSendMessage(client, chatId, message, {}, chat);
      logger.info(`Text message sent to ${chatName}`);
      return sentMessage;
    }

    throw new Error('No content provided to send');
  } catch (error) {
    logger.error(`Error sending message to ${id}: ${error.message}`);
    throw error;
  }
}

async function sendFilesByPath(client, id, filePaths, message, chatName, chat = null) {
  const results = [];
  
  // Send text message first if provided (documents don't support captions)
  if (message) {
    try {
      logger.info(`Sending text message to ${chatName}`);
      const textMessage = await safeSendMessage(client, id, message, {}, chat);
      results.push(textMessage);
      logger.info(`Text message sent successfully to ${chatName}`);
      // Small delay between text and file
      await new Promise(resolve => setTimeout(resolve, 500));
    } catch (error) {
      logger.error(`Failed to send text message: ${error.message}`);
      // Continue to send file even if text fails
    }
  }
  
  for (const filePath of filePaths) {
    const media = createMediaFromPath(filePath);
    
    // Retry logic for sending with exponential backoff
    let lastError;
    const maxRetries = 3;
    
    for (let attempt = 1; attempt <= maxRetries; attempt++) {
      try {
        logger.info(`Attempting to send file "${filePath}" to ${chatName} (attempt ${attempt}/${maxRetries})`);
        
        // Send videos as documents for better reliability with WhatsApp Web
        const media = createMediaFromPath(filePath);
        const isVideo = media.mimetype && media.mimetype.startsWith('video/');
        // Don't send caption with document - it's already sent as separate message
        const sendOptions = isVideo ? { sendMediaAsDocument: true } : {};
        
        logger.info(`Sending as ${isVideo ? 'document' : 'media'} (${media.mimetype})`);
        
        const sentMessage = await Promise.race([
          safeSendMessage(client, id, media, sendOptions, chat),
          new Promise((_, reject) => 
            setTimeout(() => reject(new Error('Send timeout after 300 seconds')), 300000)
          )
        ]);
        
        logger.info(`File "${filePath}" sent successfully to ${chatName}`);
        results.push(sentMessage);
        break; // Success, exit retry loop
        
      } catch (error) {
        lastError = error;
        const errorMsg = error.message || String(error);
        logger.warn(`Send attempt ${attempt} failed for "${filePath}": ${errorMsg}`);
        
        if (attempt < maxRetries) {
          const delayMs = Math.pow(2, attempt) * 2000; // Exponential backoff: 4s, 8s, 16s
          logger.info(`Waiting ${delayMs}ms before retry...`);
          await new Promise(resolve => setTimeout(resolve, delayMs));
        } else {
          // All retries exhausted
          throw new Error(`Failed to send file after ${maxRetries} attempts: ${errorMsg}`);
        }
      }
    }
  }
  return results;
}

async function sendFilesByUpload(client, id, files, message, chatName, chat = null) {
  const results = [];
  
  // Send text message first if provided (documents don't support captions)
  if (message) {
    try {
      logger.info(`Sending text message to ${chatName}`);
      const textMessage = await safeSendMessage(client, id, message, {}, chat);
      results.push(textMessage);
      logger.info(`Text message sent successfully to ${chatName}`);
      await new Promise(resolve => setTimeout(resolve, 500));
    } catch (error) {
      logger.error(`Failed to send text message: ${error.message}`);
    }
  }
  
  for (const file of files) {
    const media = createMediaFromFile(file);
    const isVideo = media.mimetype && media.mimetype.startsWith('video/');
    // Don't send caption with document - already sent as separate message
    const sendOptions = isVideo ? { sendMediaAsDocument: true } : {};
    logger.info(`Uploading file as ${isVideo ? 'document' : 'media'} (${media.mimetype})`);
    const sentMessage = await safeSendMessage(client, id, media, sendOptions, chat);
    logger.info(`File "${file.originalname}" sent to ${chatName}`);
    results.push(sentMessage);
  }
  return results;
}

function createMediaFromFile(file) {
  return createMedia(
    file.originalname,
    file.buffer.toString('base64'),
    file.mimetype,
  );
}

function createMediaFromPath(filePath) {
  if (!existsSync(filePath)) {
    throw new Error(`File not found: ${filePath}`);
  }

  try {
    const filename = basename(filePath);
    const data = readFileSync(filePath, { encoding: 'base64' });
    const sizeKB = (data.length * 0.75) / 1024; // Rough base64 to bytes conversion
    const sizeMB = sizeKB / 1024;
    
    logger.info(`Preparing media file: ${filename} (~${sizeMB.toFixed(2)} MB)`);
    
    // WhatsApp has a ~16MB limit for media, warn if approaching
    if (sizeMB > 15) {
      logger.warn(`File size (${sizeMB.toFixed(2)} MB) is approaching WhatsApp's limit. This may fail.`);
    }
    
    return createMedia(filename, data);
  } catch (error) {
    throw new Error(`Failed to read file ${filePath}: ${error.message}`);
  }
}

function createMedia(filename, base64Data, fallbackMimeType = null) {
  if (!isWhatsAppSupported(filename)) {
    throw new Error(`Unsupported file type: ${filename}`);
  }

  const mimetype =
    fallbackMimeType === null
      ? getMimeType(filename)
      : getMimeType(filename, fallbackMimeType);
  return new MessageMedia(mimetype, base64Data, filename);
}

async function safeSendMessage(client, id, content, options = {}, chat = null) {
  const finalOptions = { sendSeen: false, ...options };
  try {
    if (chat?.sendMessage) {
      return await chat.sendMessage(content, finalOptions);
    }
    return await client.sendMessage(id, content, finalOptions);
  } catch (error) {
    const msg = error?.message || String(error);
    if (msg.includes('markedUnread')) {
      logger.warn(`Retrying send to ${id} after markedUnread error`);
      await new Promise(resolve => setTimeout(resolve, 1000));
      const refreshedChat = await ensureChat(client, id);
      if (refreshedChat?.sendMessage) {
        return await refreshedChat.sendMessage(content, finalOptions);
      }
      return await client.sendMessage(id, content, finalOptions);
    }
    throw error;
  }
}

async function ensureChat(client, chatId) {
  try {
    return await client.getChatById(chatId);
  } catch (error) {
    logger.warn(`Chat lookup failed for ${chatId}: ${error.message}`);
    return null;
  }
}

async function getGroupID(client, groupName) {
  try {
    const chats = await client.getChats();
    const targetGroup = chats
      .filter((chat) => chat.isGroup && chat.name === groupName)
      .map((chat) => ({
        id: chat.id._serialized,
        name: chat.name,
      }))[0];

    if (targetGroup) {
      logger.info(`Group ID found for "${groupName}": ${targetGroup.id}`);
      return targetGroup.id;
    } else {
      logger.warn(`Group "${groupName}" not found`);
      return null;
    }
  } catch (error) {
    logger.error(`Error finding group "${groupName}": ${error.message}`);
    return null;
  }
}

export { sendMessage, getGroupID };
