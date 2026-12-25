import React, { useEffect } from 'react';

export const Modal = ({
  isOpen,
  onClose,
  labelledBy,
  maxWidth = 'max-w-2xl',
  backdropClassName = 'bg-[#1C1917]/50',
  panelClassName = 'bg-[#FFFFFF] border border-[#E7E2D8] rounded-2xl shadow-cream-lg',
  children,
}) => {
  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e) => {
      if (e.key === 'Escape' && onClose) {
        onClose();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby={labelledBy}
      onClick={(e) => {
        if (e.target === e.currentTarget && onClose) onClose();
      }}
      className={`fixed inset-0 z-50 flex items-center justify-center p-4 backdrop-blur-sm animate-fade-in print:static print:p-0 print:bg-white ${backdropClassName}`}
    >
      <div className={`relative w-full ${maxWidth} overflow-hidden animate-slide-down ${panelClassName}`}>
        {children}
      </div>
    </div>
  );
};

export default Modal;
