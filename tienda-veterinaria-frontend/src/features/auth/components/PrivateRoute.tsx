import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { LoadingSpinner } from '@/shared';
import { useAuthStore } from '../store/useAuthStore';

const PrivateRoute = ({ requireStaff = false }) => {
  const isAuthenticated = useAuthStore((state) => state.isAuthenticated);
  const isStaff = useAuthStore((state) => state.isStaff);
  const isLoading = useAuthStore((state) => state.isLoading);

  const location = useLocation();

  if (isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-paper">
        <LoadingSpinner />
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  if (requireStaff && !isStaff) {
    return <Navigate to="/" replace />;
  }

  return <Outlet />;
};

export default PrivateRoute;
