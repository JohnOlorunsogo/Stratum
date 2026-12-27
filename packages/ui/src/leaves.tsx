import type { ReactNode } from "react";
import { Tab, TabList, TabPanel, Tabs } from "react-aria-components";

interface LeavesProps {
  label: string;
  leaves: { id: string; text: string; content: ReactNode }[];
  /** The one that is open at first. */
  start?: string | undefined;
}

/** Pages of one panel, one at a time. */
export function Leaves({ label, leaves, start }: LeavesProps) {
  return (
    <Tabs {...(start ? { defaultSelectedKey: start } : {})}>
      <TabList aria-label={label} className="tabs">
        {leaves.map((l) => (
          <Tab key={l.id} id={l.id} className="leaf">
            {l.text}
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
