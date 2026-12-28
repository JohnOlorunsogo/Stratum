import type { ComponentProps, ReactNode } from "react";
import { Tab, TabList, TabPanel, Tabs } from "react-aria-components";
import { Tip } from "./tip.tsx";

interface LeavesProps {
  label: string;
  /** `tip` says what is on the page, beyond its name. */
  leaves: { id: string; text: string; tip?: string; content: ReactNode }[];
  /** The one that is open at first. */
  start?: string | undefined;
}

/** Pages of one panel, one at a time. */
export function Leaves({ label, leaves, start }: LeavesProps) {
  return (
    <Tabs {...(start ? { defaultSelectedKey: start } : {})}>
      <TabList aria-label={label} className="tabs">
        {leaves.map(({ id, text, tip }) => (
          <Tab
            key={id}
            id={id}
            className="leaf"
            // The list draws its tabs by itself, so a tip can only go around the element of one
            {...(tip
              ? {
                  render: (props) => (
                    <Tip text={tip}>
                      <div {...(props as ComponentProps<"div">)} />
                    </Tip>
                  ),
                }
              : {})}
          >
            {text}
          </Tab>
        ))}
      </TabList>
      {leaves.map((l) => (
        <TabPanel key={l.id} id={l.id} className="leaf-page">
          {l.content}
        </TabPanel>
      ))}
    </Tabs>
  );
}
