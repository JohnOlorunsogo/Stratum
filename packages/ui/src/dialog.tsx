import type { ReactNode } from "react";
import { Dialog as AriaDialog, Heading, Modal, ModalOverlay } from "react-aria-components";

interface DialogProps {
  title: string;
  isOpen: boolean;
  /** Null when only a button inside may close it. */
  onClose: (() => void) | null;
  children: ReactNode;
}

/** Holds focus while open and gives it back when closed. Escape and a click outside close it. */
export function Dialog({ title, isOpen, onClose, children }: DialogProps) {
  return (
    <ModalOverlay
      className="overlay"
      isOpen={isOpen}
      onOpenChange={(open) => !open && onClose?.()}
      isDismissable={onClose !== null}
      isKeyboardDismissDisabled={onClose === null}
    >
      <Modal className="modal">
        <AriaDialog className="dialog">
          <Heading slot="title">{title}</Heading>
          {children}
        </AriaDialog>
      </Modal>
    </ModalOverlay>
  );
}

interface DrawerProps {
  title: string;
  isOpen: boolean;
  onClose: () => void;
  /** Stays in sight below what scrolls. */
  foot: ReactNode;
  children: ReactNode;
}

/** A dialog at the side of the window, for a longer list of settings. */
export function Drawer({ title, isOpen, onClose, foot, children }: DrawerProps) {
  return (
    <ModalOverlay
      className="overlay overlay-side"
      isOpen={isOpen}
      onOpenChange={(open) => !open && onClose()}
      isDismissable
    >
      <Modal className="modal modal-side">
        <AriaDialog className="dialog dialog-side">
          <Heading slot="title">{title}</Heading>
          <div className="dialog-scroll">{children}</div>
          <div className="dialog-foot">{foot}</div>
        </AriaDialog>
      </Modal>
    </ModalOverlay>
  );
}
