interface SkeletonLoaderProps {
  type?: 'product' | 'table' | 'checkout' | 'admin-dashboard' | 'text';
  count?: number;
  className?: string;
}

const block = 'animate-pulse rounded-sm bg-sunken motion-reduce:animate-none';

export default function SkeletonLoader({ type = 'product', count = 1, className = '' }: SkeletonLoaderProps) {
  const render = (key: number) => {
    switch (type) {
      case 'table':
        return (
          <div key={key} className={`flex items-center gap-4 border-b border-line px-6 py-4 ${className}`}>
            <div className={`h-4 w-8 ${block}`} />
            <div className={`h-4 max-w-xs flex-1 ${block}`} />
            <div className={`hidden h-4 w-24 sm:block ${block}`} />
            <div className={`h-8 w-24 ${block}`} />
          </div>
        );
      case 'checkout':
        return (
          <div key={key} className={`space-y-4 ${className}`}>
            <div className={`h-10 w-full ${block}`} />
            <div className={`h-32 w-full ${block}`} />
            <div className={`h-12 w-full ${block}`} />
          </div>
        );
      case 'admin-dashboard':
        return (
          <div key={key} className={`flex h-32 flex-col justify-between rounded-md border border-line bg-sheet p-5 ${className}`}>
            <div className={`h-3 w-1/3 ${block}`} />
            <div className={`h-8 w-1/2 ${block}`} />
          </div>
        );
      case 'text':
        return <div key={key} className={`h-4 w-full ${block} ${className}`} />;
      case 'product':
      default:
        return (
          <div key={key} className={`flex h-full flex-col overflow-hidden rounded-md border border-line bg-sheet ${className}`}>
            <div className={`aspect-square w-full rounded-none ${block}`} />
            <div className="flex flex-1 flex-col gap-3 p-4">
              <div className={`h-3 w-1/2 ${block}`} />
              <div className={`h-4 w-4/5 ${block}`} />
              <div className={`mt-auto h-6 w-1/3 ${block}`} />
              <div className={`h-10 w-full ${block}`} />
            </div>
          </div>
        );
    }
  };

  return <>{Array.from({ length: count }, (_, i) => render(i))}</>;
}
