// AI の文の印（Issue #249）。札ではなく小さな点 1 つ。手を当てると「AI の解説」と出る
export function AiDot() {
  return <span className="ai-dot" role="img" aria-label="AI の解説" title="AI の解説" />;
}
