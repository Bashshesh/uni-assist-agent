export type MessageRole = "user" | "assistant";

export type Source = {
  id: number;
  title: string;
  page?: number;
  url: string;
  excerpt: string;
};

export type Answer = {
  question: string;
  reply: string;
  sources: Source[];
  suggestions?: string;
  mode: "web" | "general" | "rag" | "no_match" | "error";
};

export type Message = {
  parts?: Answer[];
  id: string;
  role: MessageRole;
  content: string;
  sources?: Source[];
  mode?: "rag" | "general" | "no_match";
};
