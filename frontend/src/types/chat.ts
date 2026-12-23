export type MessageRole = "user" | "assistant";

export type Source = {
  id: number;
  title: string;
  page: number;
  url: string;
  excerpt: string;
};

export type Message = {
  id: string;
  role: MessageRole;
  content: string;
  sources?: Source[];
  mode?: "rag" | "general" | "no_match";
};
