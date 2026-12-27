"use client";

import { useEffect, useRef } from "react";

export function Modal({ title, eyebrow, close, children, small = false }: {
  title: string;
  eyebrow: string;
  close: () => void;
  children: React.ReactNode;
  small?: boolean;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const panel = dialog.current!;
    panel.showModal();
    return () => panel.close();
  }, []);
  return <dialog ref={dialog} className="modal-backdrop" aria-label={title}
    onCancel={event => { event.preventDefault(); close(); }} onMouseDown={(event) => { if (event.target === event.currentTarget) close(); }}>
    <section className={`editor-panel${small ? " small-editor" : ""}`}>
      <div className="editor-heading"><div><p className="eyebrow">{eyebrow}</p><h2>{title}</h2></div><button className="close-button" onClick={close} type="button" aria-label="Close">×</button></div>
      {children}
    </section>
  </dialog>;
}
