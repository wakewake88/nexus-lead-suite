/**
 * Nexus Lead & Social Suite - Live WebSocket Client
 * Streams WhatsApp campaign events from ws://<host>/ws/campaigns/stream
 */
export function createCampaignStream(url, handlers = {}) {
  let socket = null;
  let retries = 0;
  const maxRetries = 10;

  function connect() {
    socket = new WebSocket(url);

    socket.onopen = () => {
      retries = 0;
      handlers.onOpen?.();
    };

    socket.onmessage = (event) => {
      let payload;
      try {
        payload = JSON.parse(event.data);
      } catch {
        payload = { raw: event.data };
      }
      handlers.onEvent?.(payload);
    };

    socket.onerror = (err) => handlers.onError?.(err);

    socket.onclose = () => {
      handlers.onClose?.();
      if (retries < maxRetries) {
        const delay = Math.min(1000 * 2 ** retries, 30000);
        retries += 1;
        setTimeout(connect, delay);
      }
    };
  }

  connect();

  return {
    close() {
      retries = maxRetries;
      socket?.close();
    },
    get readyState() {
      return socket?.readyState;
    },
  };
}

export function defaultStreamUrl() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${location.host}/ws/campaigns/stream`;
}
