// Search page that now treats natural-language Q&A as the primary user flow.

import React, { useState } from "react";
import KnowledgeSearch from "../components/KnowledgeSearch";
import { askKnowledge, formatApiError, searchKnowledge } from "../services/api";

export default function Search(_props: { refreshToken: number }) {
  const [answer, setAnswer] = useState<Record<string, any> | null>(null);
  const [results, setResults] = useState<Array<Record<string, any>>>([]);
  const [loading, setLoading] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");
  const [fallbackMessage, setFallbackMessage] = useState("");

  const handleSearch = async (query: string) => {
    if (!query.trim()) {
      setAnswer(null);
      setResults([]);
      setErrorMessage("");
      setFallbackMessage("");
      return;
    }
    setLoading(true);
    setErrorMessage("");
    setFallbackMessage("");
    try {
      // The page asks the reasoning layer and the structured-search fallback in parallel
      // so users still get something useful even when one backend path is temporarily down.
      const [answerResult, searchResult] = await Promise.allSettled([
        askKnowledge(query),
        searchKnowledge(query),
      ]);
      let nextFallbackMessage = "";
      let nextErrorMessage = "";

      if (answerResult.status === "fulfilled") {
        setAnswer(answerResult.value);
      } else {
        setAnswer(null);
        nextFallbackMessage = `${formatApiError(
          answerResult.reason,
          "The question-answering service is temporarily unavailable."
        )} Showing related records as a fallback.`;
      }

      if (searchResult.status === "fulfilled") {
        setResults(searchResult.value.results || []);
      } else {
        setResults([]);
        const searchErrorMessage = formatApiError(
          searchResult.reason,
          "Related record retrieval is unavailable."
        );
        if (nextFallbackMessage) {
          nextErrorMessage = `${nextFallbackMessage} ${searchErrorMessage}`;
          nextFallbackMessage = "";
        } else {
          nextErrorMessage = searchErrorMessage;
        }
      }

      setErrorMessage(nextErrorMessage);
      setFallbackMessage(nextFallbackMessage);
    } finally {
      setLoading(false);
    }
  };

  return (
    <KnowledgeSearch
      onSearch={handleSearch}
      answer={answer}
      results={results}
      errorMessage={errorMessage}
      fallbackMessage={fallbackMessage}
      loading={loading}
    />
  );
}
