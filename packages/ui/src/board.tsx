import { memo, type ReactNode, useCallback, useEffect, useMemo, useRef } from "react";
import {
  Button,
  DropIndicator,
  GridList,
  GridListItem,
  isTextDropItem,
  ListLayout,
  useDragAndDrop,
  Virtualizer,
} from "react-aria-components";
import { Core } from "./art/mark.tsx";
import { Around } from "./tip.tsx";

export interface BoardCard {
  id: string;
}
export interface BoardColumn<T extends BoardCard> {
  id: string;
  name: string;
  /** What stands above the cards. */
  head: ReactNode;
  cards: T[];
}
/** Next to which card one was put. Null when the column had no other. */
export type Beside = { side: "before" | "after"; id: string } | null;

interface Shared<T extends BoardCard> {
  /** What a card is called out loud. */
  nameOf: (card: T) => string;
  children: (card: T) => ReactNode;
  mayMove: (card: T) => boolean;
  onMove: (id: string, column: string, beside: Beside) => void;
  onOpen: (id: string) => void;
}
interface BoardProps<T extends BoardCard> extends Shared<T> {
  label: string;
  columns: BoardColumn<T>[];
}

const CARD = "application/x-stratum-card";

/** Columns of cards that move by mouse, touch or keyboard. Only cards near the visible part are
 * drawn. Pass the same functions until something they use changes: cards are drawn again then. */
export function Board<T extends BoardCard>({ label, columns, onMove, ...shared }: BoardProps<T>) {
  const board = useRef<HTMLElement>(null);
  const drawn = useUnchanged(columns);
  const moved = useCallback(
    (id: string, column: string, beside: Beside) => {
      onMove(id, column, beside);
      // Someone who moved it by keyboard stays with the card
      let tries = 0;
      const follow = () => {
        if (document.activeElement !== document.body) return;
        const card = board.current?.querySelector<HTMLElement>(`[data-key="${CSS.escape(id)}"]`);
        if (card) card.focus();
        else if (++tries < 20) requestAnimationFrame(follow);
      };
      setTimeout(follow, 100);
    },
    [onMove],
  );
  return (
    <section
      ref={board}
      aria-label={label}
      className="board"
      onDragStartCapture={(e) => {
        if ((e.target as HTMLElement).closest("[role=row]")?.querySelector("[data-fixed]")) {
          e.preventDefault();
          e.stopPropagation();
        }
      }}
    >
      {drawn.map((c) => (
        <Column key={c.id} column={c} onMove={moved} {...shared} />
      ))}
    </section>
  );
}

/** The same array of cards for a column where nothing changed, so it is not drawn again. */
function useUnchanged<T extends BoardCard>(columns: BoardColumn<T>[]): BoardColumn<T>[] {
  const last = useRef(new Map<string, T[]>());
  const drawn = useMemo(
    () =>
      columns.map((c) => {
        const before = last.current.get(c.id);
        const same =
          before?.length === c.cards.length && before.every((card, i) => card === c.cards[i]);
        return same ? { ...c, cards: before } : c;
      }),
    [columns],
  );
  useEffect(() => {
    last.current = new Map(drawn.map((c) => [c.id, c.cards]));
  }, [drawn]);
  return drawn;
}

interface ColumnProps<T extends BoardCard> extends Shared<T> {
  column: BoardColumn<T>;
}

function ColumnOf<T extends BoardCard>(props: ColumnProps<T>) {
  const { column, nameOf, children, mayMove, onMove, onOpen } = props;
  const { cards } = column;
  const last = (but: string): Beside => {
    const card = cards.findLast((c) => c.id !== but);
    return card ? { side: "after", id: card.id } : null;
  };
  const beside = (target: { key: unknown; dropPosition: string }): Beside => ({
    side: target.dropPosition === "before" ? "before" : "after",
    id: String(target.key),
  });
  const { dragAndDropHooks } = useDragAndDrop<T>({
    getItems: (keys) => [...keys].map((k) => ({ [CARD]: String(k) })),
    acceptedDragTypes: [CARD],
    getDropOperation: () => "move",
    onReorder: (e) => {
      for (const key of e.keys) onMove(String(key), column.id, beside(e.target));
    },
    onInsert: async (e) => {
      for (const item of e.items)
        if (isTextDropItem(item)) onMove(await item.getText(CARD), column.id, beside(e.target));
    },
    onRootDrop: async (e) => {
      for (const item of e.items) {
        if (!isTextDropItem(item)) continue;
        const id = await item.getText(CARD);
        onMove(id, column.id, last(id));
      }
    },
    renderDropIndicator: (target) => <DropIndicator target={target} className="drop-line" />,
  });
  return (
    <div className="board-column">
      <header className="board-head">
        <h2>{column.head}</h2>
        <span className="board-count">
          {cards.length}
          <span className="visually-hidden"> {cards.length === 1 ? "task" : "tasks"}</span>
        </span>
      </header>
      <Virtualizer layout={ListLayout} layoutOptions={LAYOUT} shouldObserveItemSize>
        <GridList
          aria-label={column.name}
          className="board-cards"
          items={cards}
          dependencies={[nameOf, children, mayMove]}
          dragAndDropHooks={dragAndDropHooks}
          onAction={(id) => onOpen(String(id))}
          renderEmptyState={() => (
            <div className="board-empty">
              <span className="board-empty-core" aria-hidden="true">
                <Core size={110} />
              </span>
              <p className="quiet">No tasks here</p>
            </div>
          )}
        >
          {(card) => (
            <GridListItem textValue={nameOf(card)} className="card">
              {children(card)}
              {mayMove(card) ? (
                <Around text="Drag it. Or press Enter, choose a place with Tab, and press Enter again">
                  <Button slot="drag" className="card-grip" aria-label={`Move ${nameOf(card)}`}>
                    <svg width="8" height="14" viewBox="0 0 8 14" aria-hidden="true">
                      {[2, 7, 12].flatMap((y) =>
                        [1.5, 6.5].map((x) => (
                          <circle key={`${x} ${y}`} cx={x} cy={y} r="1.25" fill="currentColor" />
                        )),
                      )}
                    </svg>
                  </Button>
                </Around>
              ) : (
                <span data-fixed hidden />
              )}
            </GridListItem>
          )}
        </GridList>
      </Virtualizer>
    </div>
  );
}
const LAYOUT = { estimatedRowSize: 104, gap: 10, padding: 4, dropIndicatorThickness: 2 };
const Column = memo(ColumnOf) as typeof ColumnOf;
