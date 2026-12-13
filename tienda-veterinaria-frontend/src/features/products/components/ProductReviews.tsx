import type { Review } from '../types';
import { useProductReview } from '../hooks/useProductReview';
import { Star } from 'lucide-react';
import { useAuthStore } from '@/features/auth';
import { LoadingSpinner } from '@/shared';
import { Link } from 'react-router-dom';

export default function ProductReviews({ productId, reviews = [], onReviewAdded }: { productId: number; reviews?: Review[]; onReviewAdded: () => void }) {
  const { isAuthenticated } = useAuthStore();

  const { rating, setRating, comment, setComment, submitting, submitReview } = useProductReview(productId, onReviewAdded);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    submitReview();
  };

  const average = reviews.length > 0 ? reviews.reduce((acc, r) => acc + r.rating, 0) / reviews.length : 0;

  return (
    <section aria-labelledby="reviews-title" className="rounded-md border border-line bg-sheet p-6">
      <div className="mb-6 flex items-center justify-between gap-4">
        <h2 id="reviews-title" className="font-display text-2xl font-extrabold tracking-tight text-ink">Opiniones ({reviews.length})</h2>
        {reviews.length > 0 && (
          <p className="flex items-center gap-1 text-sm text-ink-soft">
            <Star className="h-4 w-4 fill-current text-brand-ink" aria-hidden="true" />
            <span className="tabular font-semibold text-ink">{average.toFixed(1)}</span>
            <span className="sr-only"> de 5</span>
          </p>
        )}
      </div>

      <div className="mb-8 max-h-96 space-y-6 overflow-y-auto pr-2">
        {reviews.length === 0 ? (
          <div className="py-6 text-ink-soft">
            <p className="font-medium text-ink">Aún no hay opiniones.</p>
            <p className="text-sm">Sé el primero en comentar.</p>
          </div>
        ) : (
          reviews.map((rev) => (
            <article key={rev.id} className="border-b border-line pb-6 last:border-0 last:pb-0">
              <div className="mb-2 flex items-center justify-between gap-3">
                <div className="flex items-center gap-3">
                  <div className="flex h-8 w-8 items-center justify-center rounded-full bg-brand-wash text-xs font-bold uppercase text-brand-ink" aria-hidden="true">
                    {rev.user_name?.charAt(0) || 'U'}
                  </div>
                  <div>
                    <p className="text-sm font-semibold text-ink">{rev.user_name}</p>
                    <div className="flex text-brand-ink" role="img" aria-label={`${rev.rating} de 5 estrellas`}>
                      {[...Array(5)].map((_, i) => (
                        <Star key={i} className={`h-3 w-3 ${i < rev.rating ? 'fill-current' : 'text-ink-faint'}`} aria-hidden="true" />
                      ))}
                    </div>
                  </div>
                </div>
                <span className="tabular text-xs text-ink-faint">{new Date(rev.created_at).toLocaleDateString()}</span>
              </div>
              <p className="pl-11 text-sm leading-relaxed text-ink-soft">{rev.comment}</p>
            </article>
          ))
        )}
      </div>

      {isAuthenticated ? (
        <form onSubmit={handleSubmit} className="border-t border-line pt-6">
          <h3 className="mb-4 font-display text-lg font-bold text-ink">Escribir una reseña</h3>
          <fieldset className="mb-4 flex items-center gap-3">
            <legend className="sr-only">Calificación</legend>
            <span className="text-sm font-medium text-ink" aria-hidden="true">Calificación:</span>
            <div className="flex gap-1">
              {[1, 2, 3, 4, 5].map((star) => (
                <button
                  key={star}
                  type="button"
                  onClick={() => setRating(star)}
                  aria-label={`${star} de 5 estrellas`}
                  aria-pressed={star === rating}
                  className={`rounded-sm p-1 transition-colors duration-200 ${star <= rating ? 'text-brand-ink' : 'text-ink-faint hover:text-ink-soft'}`}
                >
                  <Star className={`h-6 w-6 ${star <= rating ? 'fill-current' : ''}`} aria-hidden="true" />
                </button>
              ))}
            </div>
          </fieldset>

          <label htmlFor="review-comment" className="mb-1.5 block text-sm font-medium text-ink">Tu opinión</label>
          <textarea
            id="review-comment"
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            placeholder="¿Qué te pareció el producto?"
            rows={3}
            className="mb-4 w-full rounded-sm border border-line-strong bg-sheet px-3 py-2 text-base text-ink placeholder:text-ink-faint focus:border-brand focus:outline-none"
            required
          />

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={submitting}
              className="inline-flex h-10 items-center justify-center gap-2 rounded-sm bg-brand px-4 text-sm font-semibold text-on-brand transition-colors duration-200 hover:bg-brand-hover disabled:cursor-not-allowed disabled:bg-sunken disabled:text-ink-faint"
            >
              {submitting ? <LoadingSpinner /> : "Publicar opinión"}
            </button>
          </div>
        </form>
      ) : (
        <div className="rounded-md border border-line bg-sunken p-5">
          <p className="font-semibold text-ink">¿Compraste este producto?</p>
          <p className="mt-1 text-sm text-ink-soft">
            <Link to="/login" className="font-semibold text-brand-ink underline-offset-2 hover:underline">Inicia sesión</Link> para compartir tu experiencia con otros usuarios.
          </p>
        </div>
      )}
    </section>
  );
}
