import type { ReactNode } from 'react';
import { Helmet } from 'react-helmet-async';

interface AdminPageHeaderProps {
  title: string;
  description?: string;
  actions?: ReactNode;
  back?: ReactNode;
}

export default function AdminPageHeader({ title, description, actions, back }: AdminPageHeaderProps) {
  return (
    <div className="mb-8">
      <Helmet>
        <title>{`${title} · Admin VetShop`}</title>
      </Helmet>
      {back && <div className="mb-4">{back}</div>}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="font-display text-3xl font-extrabold tracking-tight text-ink">{title}</h1>
          {description && <p className="mt-1.5 text-ink-soft">{description}</p>}
        </div>
        {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
      </div>
    </div>
  );
}
