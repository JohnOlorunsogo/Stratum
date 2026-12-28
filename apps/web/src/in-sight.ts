/** On a phone the places stand in one row that scrolls. This keeps the open one in sight. */
import { useLocation } from "@tanstack/react-router";
import { type RefObject, useEffect } from "react";

export function useOpenInSight(places: RefObject<HTMLElement | null>) {
  const { pathname } = useLocation();
  // Again on each new page, which opens another place
  useEffect(() => {
    if (!matchMedia("(max-width: 900px)").matches) return;
    places.current
      ?.querySelector<HTMLElement>('[aria-current="page"]')
      ?.scrollIntoView({ inline: "center", block: "nearest" });
  }, [places, pathname]);
}
