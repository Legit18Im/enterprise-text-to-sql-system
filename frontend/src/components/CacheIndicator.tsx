interface CacheIndicatorProps {
  fromCache: boolean;
  matchType?: string;
  similarity?: number;
}

export default function CacheIndicator({
  fromCache,
  matchType,
  similarity,
}: CacheIndicatorProps) {
  if (!fromCache) {
    return (
      <span className="badge badge-gray">
        <span className="h-1.5 w-1.5 rounded-full bg-gray-500" />
        Live query
      </span>
    );
  }

  const isFuzzy = matchType === "fuzzy";
  const label = isFuzzy
    ? `Cache hit — fuzzy ${similarity?.toFixed(0)}%`
    : "Cache hit — exact";

  return (
    <span className="badge badge-green">
      <span className="relative flex h-1.5 w-1.5">
        <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-60" />
        <span className="relative inline-flex rounded-full h-1.5 w-1.5 bg-emerald-500" />
      </span>
      {label}
    </span>
  );
}
