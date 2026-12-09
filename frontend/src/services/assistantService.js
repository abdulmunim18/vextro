import apiClient from "../api/httpClient";

export async function createAssistantConversation(payload = {}) {
  const response = await apiClient.post(
    "/assistant/conversations",
    payload,
  );
  return response.data;
}

export async function getAssistantConversations() {
  const response = await apiClient.get(
    "/assistant/conversations",
  );
  return response.data;
}

export async function getAssistantConversation(
  conversationId,
  { beforeMessageId, messageLimit = 100 } = {},
) {
  const response = await apiClient.get(
    `/assistant/conversations/${conversationId}`,
    {
      params: {
        message_limit: messageLimit,
        ...(beforeMessageId ? { before_message_id: beforeMessageId } : {}),
      },
    },
  );
  return response.data;
}

export async function sendAssistantMessage(
  conversationId,
  content,
) {
  const response = await apiClient.post(
    `/assistant/conversations/${conversationId}/messages`,
    { content },
    // The server may try two language models before it answers, up to 12
    // seconds together. The default 15-second limit sometimes gave up while
    // the server was still saving the reply.
    { timeout: 30000 },
  );
  return response.data;
}
