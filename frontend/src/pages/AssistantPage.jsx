import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  createAssistantConversation,
  getAssistantConversation,
  getAssistantConversations,
  sendAssistantMessage,
} from "../services/assistantService";
import { getApiErrorMessage } from "../utils/apiError";

const quickPrompts = [
  "What is the lowest price for Samsung Galaxy A55?",
  "Compare Samsung Galaxy A55 and Apple iPhone 15",
  "Should I buy Samsung Galaxy A55 now or wait?",
  "80k ke andar best phone recommend karo",
];

const activeConversationStorageKey = "vextro_assistant_active_conversation";

// Buttons for the assistant's "create this price alert?" question, in the
// language the shopper used.
const confirmationReplies = {
  en: [
    { label: "Yes, create it", text: "yes", primary: true },
    { label: "No", text: "no" },
  ],
  roman_ur: [
    { label: "Haan, laga do", text: "haan", primary: true },
    { label: "Nahi", text: "nahi" },
  ],
  ur: [
    { label: "ہاں، لگا دیں", text: "ہاں", primary: true },
    { label: "نہیں", text: "نہیں" },
  ],
};

function AssistantPage() {
  const [conversations, setConversations] = useState([]);
  const [activeConversation, setActiveConversation] = useState(null);
  const [draft, setDraft] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isLoadingOlder, setIsLoadingOlder] = useState(false);
  const [isSending, setIsSending] = useState(false);
  const [error, setError] = useState("");
  const messagesRef = useRef(null);
  const sendLockRef = useRef(false);
  const skipAutoScrollRef = useRef(false);

  const loadConversation = useCallback(async (conversationId) => {
    setError("");

    try {
      const conversation = await getAssistantConversation(conversationId);
      setActiveConversation(conversation);
      window.localStorage.setItem(
        activeConversationStorageKey,
        String(conversation.id),
      );
    } catch (requestError) {
      setError(getApiErrorMessage(requestError));
    }
  }, []);

  const loadWorkspace = useCallback(async () => {
    setIsLoading(true);
    setError("");

    try {
      const data = await getAssistantConversations();
      const items = Array.isArray(data?.items) ? data.items : [];
      setConversations(items);

      if (items[0]) {
        const storedConversationId = Number(
          window.localStorage.getItem(activeConversationStorageKey),
        );
        const preferredConversation = items.find(
          (conversation) => conversation.id === storedConversationId,
        );
        await loadConversation(preferredConversation?.id || items[0].id);
      } else {
        window.localStorage.removeItem(activeConversationStorageKey);
      }
    } catch (requestError) {
      setError(getApiErrorMessage(requestError));
    } finally {
      setIsLoading(false);
    }
  }, [loadConversation]);

  useEffect(() => {
    const timeoutId = window.setTimeout(loadWorkspace, 0);
    return () => window.clearTimeout(timeoutId);
  }, [loadWorkspace]);

  useEffect(() => {
    const messagesElement = messagesRef.current;
    if (!messagesElement) {
      return;
    }
    if (skipAutoScrollRef.current) {
      skipAutoScrollRef.current = false;
      return;
    }
    messagesElement.scrollTo({
      top: messagesElement.scrollHeight,
      behavior: "smooth",
    });
  }, [activeConversation?.messages]);

  async function handleNewConversation() {
    window.localStorage.removeItem(activeConversationStorageKey);
    setActiveConversation(null);
    setDraft("");
    setError("");
  }

  async function handleLoadOlderMessages() {
    const currentMessages = activeConversation?.messages || [];
    const oldestMessageId = currentMessages[0]?.id;
    if (!activeConversation?.id || !oldestMessageId || isLoadingOlder) {
      return;
    }

    const messagesElement = messagesRef.current;
    const previousHeight = messagesElement?.scrollHeight || 0;
    setIsLoadingOlder(true);
    setError("");
    try {
      const olderPage = await getAssistantConversation(
        activeConversation.id,
        { beforeMessageId: oldestMessageId },
      );
      skipAutoScrollRef.current = true;
      setActiveConversation((current) => ({
        ...current,
        ...olderPage,
        messages: [...(olderPage.messages || []), ...(current?.messages || [])],
      }));
      window.requestAnimationFrame(() => {
        if (messagesElement) {
          messagesElement.scrollTop = messagesElement.scrollHeight - previousHeight;
        }
      });
    } catch (requestError) {
      setError(getApiErrorMessage(requestError));
    } finally {
      setIsLoadingOlder(false);
    }
  }

  async function handleSend(event, quickReply) {
    event?.preventDefault();
    const content = (quickReply ?? draft).trim();

    if (!content || isSending || sendLockRef.current) {
      return;
    }

    sendLockRef.current = true;
    setIsSending(true);
    setError("");

    try {
      let conversationId = activeConversation?.id;

      if (!conversationId) {
        const created = await createAssistantConversation();
        conversationId = created.id;
        setConversations((current) => [created, ...current]);
      }

      if (quickReply === undefined) {
        setDraft("");
      }
      await sendAssistantMessage(conversationId, content);
      const [detail, listData] = await Promise.all([
        getAssistantConversation(conversationId),
        getAssistantConversations(),
      ]);
      setActiveConversation(detail);
      window.localStorage.setItem(
        activeConversationStorageKey,
        String(detail.id),
      );
      setConversations(listData.items || []);
    } catch (requestError) {
      if (quickReply === undefined) {
        setDraft(content);
      }
      setError(getApiErrorMessage(requestError));
    } finally {
      sendLockRef.current = false;
      setIsSending(false);
    }
  }

  function applyPrompt(prompt) {
    setDraft(prompt);
  }

  const messages = activeConversation?.messages || [];

  return (
    <section className="min-h-[calc(100vh-145px)] overflow-x-hidden bg-slate-50 py-10">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="mb-8">
          <p className="text-xs font-black uppercase tracking-[0.18em] text-blue-600">Grounded shopping assistant</p>
          <h1 className="mt-3 text-4xl font-black tracking-[-0.04em] text-slate-950">Ask VEXTRO about stored products and prices</h1>
          <p className="mt-4 max-w-3xl text-sm leading-7 text-slate-600">Responses use VEXTRO catalog, marketplace offers and price history. The assistant will clarify missing products instead of inventing prices.</p>
        </div>

        <div className="grid min-h-[680px] min-w-0 overflow-hidden rounded-3xl border border-slate-200 bg-white shadow-xl lg:h-[calc(100vh-12rem)] lg:max-h-[900px] lg:grid-cols-[300px_minmax(0,1fr)]">
          <aside className="border-b border-slate-200 bg-slate-950 p-5 text-white lg:overflow-y-auto lg:border-b-0 lg:border-r">
            <button type="button" onClick={handleNewConversation} className="min-h-12 w-full rounded-xl bg-blue-600 px-4 text-sm font-black">+ New conversation</button>
            <p className="mt-6 text-xs font-black uppercase tracking-wide text-slate-400">Conversation history</p>
            <div className="mt-3 grid gap-2">
              {conversations.map((conversation) => (
                <button key={conversation.id} type="button" onClick={() => loadConversation(conversation.id)} className={`rounded-xl p-3 text-left text-sm font-bold transition ${activeConversation?.id === conversation.id ? "bg-white text-slate-950" : "bg-white/5 text-slate-300 hover:bg-white/10"}`}>
                  <span className="line-clamp-2">{conversation.title}</span>
                </button>
              ))}
              {!isLoading && conversations.length === 0 ? <p className="rounded-xl border border-white/10 p-4 text-xs leading-6 text-slate-400">Your saved conversations will appear here.</p> : null}
            </div>
          </aside>

          <div className="flex min-h-[680px] min-w-0 flex-col lg:min-h-0">
            <div ref={messagesRef} className="min-h-0 flex-1 overflow-y-auto overscroll-contain p-5 sm:p-8">
              {isLoading ? <div className="h-36 animate-pulse rounded-2xl bg-slate-100" /> : null}
              {!isLoading && messages.length === 0 ? (
                <div className="mx-auto max-w-3xl py-10 text-center">
                  <span className="mx-auto grid size-16 place-items-center rounded-2xl bg-blue-100 text-3xl">V</span>
                  <h2 className="mt-5 text-2xl font-black text-slate-950">Start with a grounded question</h2>
                  <div className="mt-7 grid gap-3 sm:grid-cols-2">
                    {quickPrompts.map((prompt) => <button key={prompt} type="button" onClick={() => applyPrompt(prompt)} className="rounded-2xl border border-slate-200 p-4 text-left text-sm font-semibold leading-6 text-slate-700 transition hover:border-blue-300 hover:bg-blue-50">{prompt}</button>)}
                  </div>
                </div>
              ) : null}

              {activeConversation?.has_more_messages ? (
                <div className="mb-5 text-center">
                  <button type="button" onClick={handleLoadOlderMessages} disabled={isLoadingOlder} className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-xs font-black text-slate-700 transition hover:border-blue-400 hover:text-blue-700 disabled:opacity-50">
                    {isLoadingOlder ? "Loading..." : "Load older messages"}
                  </button>
                </div>
              ) : null}

              <div className="space-y-5">
                {messages.map((message, messageIndex) => (
                  <article key={message.id} className={`flex ${message.role === "user" ? "justify-end" : "justify-start"}`}>
                    <div className={`max-w-[85%] break-words rounded-2xl px-5 py-4 text-sm leading-7 [overflow-wrap:anywhere] ${message.role === "user" ? "bg-blue-600 text-white" : "border border-slate-200 bg-slate-50 text-slate-800"}`}>
                      {message.role === "assistant" && message.intent ? <span className="mb-2 inline-flex rounded-full bg-blue-100 px-2.5 py-1 text-[10px] font-black uppercase tracking-wide text-blue-700">{message.intent.replaceAll("_", " ")}</span> : null}
                      <p dir="auto">{message.content}</p>
                      {message.role === "assistant" && message.grounded_data?.pending_confirmation && messageIndex === messages.length - 1 ? (
                        <div className="mt-3 flex flex-wrap gap-2">
                          {(confirmationReplies[message.entities?.language] || confirmationReplies.en).map((reply) => (
                            <button key={reply.text} type="button" disabled={isSending} onClick={(event) => handleSend(event, reply.text)} className={`rounded-xl px-4 py-2 text-xs font-black transition disabled:opacity-50 ${reply.primary ? "bg-blue-600 text-white hover:bg-blue-700" : "border border-slate-300 bg-white text-slate-700 hover:border-slate-400"}`}>
                              {reply.label}
                            </button>
                          ))}
                        </div>
                      ) : null}
                      {message.role === "assistant" && Array.isArray(message.grounded_data?.recommendations) && message.grounded_data.recommendations.length > 0 ? (
                        <div className="mt-4 grid gap-2 sm:grid-cols-2">
                          {message.grounded_data.recommendations.slice(0, 4).map((product) => (
                            <Link key={product.id} to={`/products/${product.id}`} className="rounded-xl border border-slate-200 bg-white p-3 transition hover:border-blue-300 hover:bg-blue-50">
                              <span className="block font-black text-slate-950">{product.name}</span>
                              {product.lowest_price ? <span className="mt-1 block text-xs font-bold text-blue-700">From PKR {Number(product.lowest_price).toLocaleString("en-PK", { maximumFractionDigits: 0 })}</span> : null}
                            </Link>
                          ))}
                        </div>
                      ) : null}
                      {message.role === "assistant" && Array.isArray(message.grounded_data?.items) && message.grounded_data.items.length >= 2 ? (
                        <div className="mt-4 overflow-x-auto rounded-xl border border-slate-200 bg-white">
                          <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                            <thead className="bg-slate-100 text-slate-600">
                              <tr>
                                <th className="px-3 py-2 font-black">Product</th>
                                <th className="px-3 py-2 font-black">Lowest price</th>
                                <th className="px-3 py-2 font-black">RAM</th>
                                <th className="px-3 py-2 font-black">Storage</th>
                                <th className="px-3 py-2 font-black">Rating</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-100">
                              {message.grounded_data.items.map((item) => {
                                const listings = Array.isArray(item.listings?.items) ? item.listings.items : [];
                                const variants = Array.isArray(item.product?.variants) ? item.product.variants : [];
                                const prices = listings.map((listing) => Number(listing.current_price)).filter(Number.isFinite);
                                const ratings = listings
                                  .filter((listing) => listing.rating !== null && listing.rating !== undefined)
                                  .map((listing) => Number(listing.rating))
                                  .filter(Number.isFinite);
                                const ram = [...new Set(variants.map((variant) => variant.ram_gb).filter(Boolean))];
                                const storage = [...new Set(variants.map((variant) => variant.storage_gb).filter(Boolean))];
                                return (
                                  <tr key={item.product.id}>
                                    <td className="px-3 py-3 font-black text-slate-950"><Link className="hover:text-blue-700" to={`/products/${item.product.id}`}>{item.product.name}</Link></td>
                                    <td className="px-3 py-3">{prices.length ? `PKR ${Math.min(...prices).toLocaleString("en-PK")}` : "Not available"}</td>
                                    <td className="px-3 py-3">{ram.length ? ram.map((value) => `${value}GB`).join(", ") : "—"}</td>
                                    <td className="px-3 py-3">{storage.length ? storage.map((value) => `${value}GB`).join(", ") : "—"}</td>
                                    <td className="px-3 py-3">{ratings.length ? Math.max(...ratings).toFixed(1) : "—"}</td>
                                  </tr>
                                );
                              })}
                            </tbody>
                          </table>
                        </div>
                      ) : null}
                      {message.role === "assistant" && message.data_timestamp ? <p className="mt-2 text-[10px] font-bold uppercase tracking-wide text-slate-400">Latest source data {new Date(message.data_timestamp).toLocaleString("en-PK")}</p> : null}
                    </div>
                  </article>
                ))}
              </div>
            </div>

            <form onSubmit={handleSend} className="border-t border-slate-200 bg-white p-4 sm:p-6">
              {error ? <div className="mb-3 rounded-xl border border-red-200 bg-red-50 p-3 text-sm font-semibold text-red-700" role="alert">{error}</div> : null}
              <div className="flex gap-3">
                <textarea value={draft} onChange={(event) => setDraft(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); handleSend(event); } }} rows="2" maxLength="2000" placeholder="Ask naturally: 80k ke andar Samsung phone recommend karo..." className="min-h-14 flex-1 resize-none rounded-2xl border border-slate-300 px-4 py-3 text-sm outline-none focus:border-blue-500 focus:ring-4 focus:ring-blue-100" />
                <button type="submit" disabled={isSending || !draft.trim()} className="min-w-24 rounded-2xl bg-blue-600 px-5 text-sm font-black text-white disabled:opacity-50">{isSending ? "Sending..." : "Send"}</button>
              </div>
              <p className="mt-2 text-xs text-slate-500">VEXTRO does not invent missing prices or guarantee future market movements.</p>
            </form>
          </div>
        </div>
      </div>
    </section>
  );
}

export default AssistantPage;
