import { createContext, useContext, useMemo, useState } from 'react';
import api from '../services/api.js';

const ReviewContext = createContext(null);

export function ReviewProvider({ children }) {
  const [version, setVersion] = useState(0);
  const [lastAction, setLastAction] = useState(null);

  const submitReview = async (payload) => {
    const result = await api.submitReview(payload);
    setLastAction(result);
    setVersion((v) => v + 1);
    return result;
  };

  const value = useMemo(() => ({ version, lastAction, submitReview }), [version, lastAction]);
  return <ReviewContext.Provider value={value}>{children}</ReviewContext.Provider>;
}

export function useReviewContext() {
  const value = useContext(ReviewContext);
  if (!value) throw new Error('useReviewContext must be used inside ReviewProvider');
  return value;
}
