export interface CloudinaryUploadSession {
  document_id: string;
  filename: string;
  public_id: string;
  timestamp: number;
  signature: string;
  api_key: string;
  cloud_name: string;
}

/** Upload directly from the browser to Cloudinary, keeping file bytes off Vercel Functions. */
export function uploadToCloudinary(
  file: File,
  session: CloudinaryUploadSession,
  onProgress?: (loaded: number, total: number) => void,
): Promise<void> {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open('POST', `https://api.cloudinary.com/v1_1/${encodeURIComponent(session.cloud_name)}/raw/upload`);
    request.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress?.(event.loaded, event.total);
    };
    request.onerror = () => reject(new Error('Network error while sending the file to storage.'));
    request.onabort = () => reject(new Error('The file upload was cancelled.'));
    request.onload = () => {
      if (request.status >= 200 && request.status < 300) {
        try {
          const result = JSON.parse(request.responseText) as { public_id?: string };
          if (result.public_id === session.public_id) resolve();
          else reject(new Error('Storage returned an unexpected file reference.'));
        } catch {
          reject(new Error('Storage returned an unreadable response.'));
        }
        return;
      }
      let message = 'Storage could not accept this file.';
      try {
        const result = JSON.parse(request.responseText) as { error?: { message?: string } };
        message = result.error?.message || message;
      } catch { /* Keep the simple fallback. */ }
      reject(new Error(message));
    };

    const body = new FormData();
    body.append('file', file);
    body.append('api_key', session.api_key);
    body.append('timestamp', String(session.timestamp));
    body.append('signature', session.signature);
    body.append('public_id', session.public_id);
    request.send(body);
  });
}
