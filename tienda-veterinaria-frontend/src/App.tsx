import React, { Suspense, lazy, useEffect } from 'react';
import { Routes, Route } from 'react-router-dom';
import { ToastContainer } from 'react-toastify';
import 'react-toastify/dist/ReactToastify.css';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

import HomePage from './pages/HomePage';
import { ProductsPage, ProductDetailPage } from './features/products';
import { CartPage, CheckoutPage, SuccessPage } from './features/cart';
import { LoginPage, RegisterPage, ResetPasswordRequestPage, ResetPasswordConfirmPage, ChangePasswordPage, ProfilePage, PrivateRoute, useAuthStore } from './features/auth';
import NotFoundPage from './pages/NotFoundPage'; // <--- 404

// El panel de administración (con recharts) solo lo usa el staff: se descarga aparte, al entrar en él.
const loadAdmin = () => import('./features/admin');
const AdminPanelPage = lazy(() => loadAdmin().then((m) => ({ default: m.AdminPanelPage })));
const AdminProductListPage = lazy(() => loadAdmin().then((m) => ({ default: m.AdminProductListPage })));
const AdminProductFormPage = lazy(() => loadAdmin().then((m) => ({ default: m.AdminProductFormPage })));
const AdminProductImageManagerPage = lazy(() => loadAdmin().then((m) => ({ default: m.AdminProductImageManagerPage })));
const AdminCategoryListPage = lazy(() => loadAdmin().then((m) => ({ default: m.AdminCategoryListPage })));
const AdminCategoryFormPage = lazy(() => loadAdmin().then((m) => ({ default: m.AdminCategoryFormPage })));
const AdminUserListPage = lazy(() => loadAdmin().then((m) => ({ default: m.AdminUserListPage })));
const AdminUserDetailPage = lazy(() => loadAdmin().then((m) => ({ default: m.AdminUserDetailPage })));
const AdminLayout = lazy(() => loadAdmin().then((m) => ({ default: m.AdminLayout })));


import { Header, Footer, ScrollToTop, LoadingSpinner, useThemeStore } from './shared';
import { useCartStore } from './features/cart';


const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false, 
      staleTime: 1000 * 60 * 5,    
      retry: 1,             
    },
  },
});

interface LayoutProps {
  children: React.ReactNode;
}

const LayoutWithHeader = ({ children }: LayoutProps) => (
  <div className="flex flex-col min-h-screen">
    <Header />
    <main className="flex-grow w-full">{children}</main>
    <Footer />
  </div>
);

const App = () => {
  const theme = useThemeStore((state) => state.theme);
  const checkAuth = useAuthStore((state) => state.checkAuth);
  const fetchCart = useCartStore((state) => state.fetchCart);
  
  const isDark = theme === 'dark';

  useEffect(() => {
    checkAuth();
    fetchCart();
  }, [checkAuth, fetchCart]);

  return (
    <QueryClientProvider client={queryClient}>
      <div className={`min-h-screen flex flex-col w-full font-sans ${isDark ? 'bg-gray-900 text-white' : 'bg-gray-50 text-gray-900'}`}>
        <ScrollToTop />
        <ToastContainer 
          position="top-right" 
          autoClose={3000} 
          theme={isDark ? "dark" : "light"}
        />
        <Routes>
          {/* --- RUTAS PÚBLICAS --- */}
          <Route path="/" element={<LayoutWithHeader><HomePage /></LayoutWithHeader>} />
          <Route path="/products" element={<LayoutWithHeader><ProductsPage /></LayoutWithHeader>} />
          <Route path="/products/:id" element={<LayoutWithHeader><ProductDetailPage /></LayoutWithHeader>} />
          <Route path="/cart" element={<LayoutWithHeader><CartPage /></LayoutWithHeader>} />
          
          {/* Auth Public */}
          <Route path="/login" element={<LayoutWithHeader><LoginPage /></LayoutWithHeader>} />
          <Route path="/register" element={<LayoutWithHeader><RegisterPage /></LayoutWithHeader>} />
          <Route path="/request-password-reset" element={<LayoutWithHeader><ResetPasswordRequestPage /></LayoutWithHeader>} />
          <Route path="/reset-password-confirm" element={<LayoutWithHeader><ResetPasswordConfirmPage /></LayoutWithHeader>} />

          {/* --- RUTAS PRIVADAS (USUARIOS LOGUEADOS) --- */}
          <Route element={<PrivateRoute />}>
              <Route path="/profile" element={<LayoutWithHeader><ProfilePage /></LayoutWithHeader>} />
              <Route path="/change-password" element={<LayoutWithHeader><ChangePasswordPage /></LayoutWithHeader>} />
              <Route path="/checkout" element={<CheckoutPage />} /> 
              <Route path="/success" element={<SuccessPage />} />
          </Route>

          {/* --- RUTAS ADMIN (SOLO STAFF) --- */}
          <Route element={<PrivateRoute requireStaff={true} />}>
              <Route path="/admin-panel" element={<Suspense fallback={<LoadingSpinner />}><AdminLayout /></Suspense>}>
                  <Route index element={<AdminPanelPage />} />
                  
                  {/* Productos */}
                  <Route path="products" element={<AdminProductListPage />} />
                  <Route path="productos" element={<AdminProductListPage />} />
                  <Route path="productos/new" element={<AdminProductFormPage />} />
                  <Route path="productos/edit/:slug" element={<AdminProductFormPage />} />
                  <Route path="productos/:slug/imagenes" element={<AdminProductImageManagerPage />} />

                  {/* Categorías */}
                  <Route path="categories" element={<AdminCategoryListPage />} />
                  <Route path="categorias" element={<AdminCategoryListPage />} />
                  <Route path="categorias/new" element={<AdminCategoryFormPage />} />
                  <Route path="categorias/edit/:slug" element={<AdminCategoryFormPage />} />

                  {/* Usuarios */}
                  <Route path="users" element={<AdminUserListPage />} />
                  <Route path="usuarios" element={<AdminUserListPage />} />
                  <Route path="usuarios/:id" element={<AdminUserDetailPage />} />

                  {/* Fallback Admin */}
                  <Route path="*" element={<AdminPanelPage />} />
              </Route>
          </Route>
          
          {/* --- 404 NOT FOUND  --- */}
          <Route path="*" element={<LayoutWithHeader><NotFoundPage /></LayoutWithHeader>} />

        </Routes>
      </div>
    </QueryClientProvider>
  );
};

export default App;
