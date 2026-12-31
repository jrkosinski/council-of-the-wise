# 0021: A Judge in an Open Moot

Decided 2026-12-31.

## Decision

A moot can have a judge in either order. In an open moot it reads after every `judge.every` turns of
the seats, counted as they go in, on a thread of its own while the seats go on writing. A line it
writes goes in as the next turn. The refusal of the two together, there since the judge was built,
is gone.

## Why

- John wanted a moot of his in the open order, and its judge kept it in round-robin (31 December).
  Open moots drift too
- A count of turns over a clock: `every` means the same in both orders, the reads are known from the
  transcript when a moot goes on or is switched, and a slow conversation isn't read twice over the
  same turns

## Consequences

- The seats don't stop for the judge. What goes in while it reads counts toward its next read, and
  if several reads' worth goes in, it reads once
- Its line is news to every seat: the quiet ones reply again, and one still writing sees the line in
  its second look. A quiet moot doesn't end while the judge is reading, since its line could wake it
- The last turn is a seat's, as in round-robin. The judge starts no read without a seat's turn left
  after it, and drops a line that would now take the last one
- A pass is never written. In round-robin a pass that changed the shared folder is a turn with no
  text; here the change could be any seat's, and the next turn records it
- A switch to round-robin waits for a read in progress and writes its line. Stop drops it
- The judge gets no second look, and its line can speak to a conversation that has moved on.
  UNKNOWNS.md keeps the question open
