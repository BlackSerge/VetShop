// Sin @types/canvas-confetti instalado: solo se declara la parte de la API que usa la app.
declare module 'canvas-confetti' {
  interface Options {
    particleCount?: number;
    angle?: number;
    spread?: number;
    origin?: { x?: number; y?: number };
    colors?: string[];
  }

  export default function confetti(options?: Options): Promise<null> | null;
}
