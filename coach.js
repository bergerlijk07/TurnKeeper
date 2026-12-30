// Turns the numbers the hook recorded into advice about where tokens go. No prompt text is used.
const sum = (values) => values.reduce((a, b) => a + (Number(b) || 0), 0);
const many = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
const LONG = 150000; // tokens of context in one request

// Findings, largest cost first. `cost` is what went on that habit, not all of it avoidable.
function coach(chats) {
  const measured = chats.filter((chat) => chat.detail && chat.detail.peak);
  // Only Claude Code splits cost by kind, so shares are of its cost alone.
  const total = sum(measured.filter((chat) => chat.detail.read !== undefined).map((chat) => chat.cost));
  const part = (key) => sum(measured.map((chat) => chat.detail[key]));
  const share = (value) => (total > 0 ? value / total : 0);
  const found = [];
  const add = (cost, action, title, seen, tip) => found.push({ cost, action, title, seen, tip });

  const read = part('read');
  if (share(read) >= 0.3) {
    add(read, 'Start a new chat for each task', 'Re-sending long chat history',
      `${Math.round(100 * share(read))}% of estimated cost went on reading earlier messages again.`,
      'Start a new chat for each new task. Every turn re-sends everything before it.');
  }
  const long = measured.filter((chat) => chat.detail.peak >= LONG);
  if (long.length) {
    add(0, 'Compact before chats get huge', 'Chats that grew very large',
      `${many(long.length, 'chat')} passed ${LONG / 1000}k tokens of context.`,
      'Run /compact, or use Continue in New Chat before a chat gets this big.');
  }
  const rebuilds = part('rebuilds');
  if (rebuilds) {
    add(part('write'), 'After a long break, start fresh', 'Rebuilding the cache',
      `The context was written again ${many(rebuilds, 'time')}. The cost shown is all cache writing.`,
      'This often follows a long break or a model switch. After a break, continue in a new chat.');
  }
  const heavy = part('subagents');
  if (share(heavy) >= 0.25) {
    add(heavy, 'Save subagents for big jobs', 'Subagents', `${Math.round(100 * share(heavy))}% of estimated cost was spent by subagents.`,
      'Ask for them only for large, separate jobs. Each one starts by reading from scratch.');
  }
  const small = measured.filter((chat) => /opus|fable/.test(chat.detail.model) && chat.turns <= 3);
  if (small.length) {
    add(0, 'Use a lighter model for quick asks', 'A top-tier model for short chats',
      `${many(small.length, 'chat')} of 3 turns or fewer ran mostly on Opus or Fable.`,
      'For quick questions and small edits, pick Sonnet or Haiku.');
  }
  const big = part('bigResults');
  if (big) {
    add(0, 'Read only the lines you need', 'Very large tool results', `${many(big, 'result')} of roughly 10k tokens or more.`,
      'Point to the file and lines, or filter command output, instead of loading all of it.');
  }
  const repeats = sum(chats.map((chat) => chat.repeats));
  if (repeats) {
    add(0, 'Paste the exact error', 'Asking again', `${many(repeats, 'prompt')} repeated an earlier one or said it still did not work.`,
      'Include the exact error, what you expected and what happened.');
  }
  return { measured: measured.length, findings: found.sort((a, b) => b.cost - a.cost)
    .map((item) => ({ ...item, cost: item.cost > 0 ? `$${item.cost.toFixed(2)}` : '' })) };
}

module.exports = { coach };
