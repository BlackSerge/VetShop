import { useState, useEffect, useCallback } from 'react';
import { toast } from 'react-toastify';
import { Eye, Trash2, UserCheck, UserX, Shield, ShieldOff, Crown, Search } from 'lucide-react';
import { Link } from 'react-router-dom';
import adminService from '../services/adminService';
import AdminTable from '../components/AdminTable';
import AdminPageHeader from '../components/AdminPageHeader';
import AdminPagination from '../components/AdminPagination';
import RowAction from '../components/RowAction';
import { fieldClass } from '../components/fieldStyles';
import { ConfirmModal } from '@/shared';
import type { AdminUser } from '../types';
import { accountPermissions } from '../permissions';
import { useAuthStore } from '@/features/auth';
import { getErrorMessage } from '@/utils/errorHandler';

type ModalType = 'delete' | 'vip' | 'staff' | 'status';

interface ModalConfig {
  isOpen: boolean;
  type: ModalType | null;
  user: AdminUser | null;
}

export default function AdminUserListPage() {
  const me = useAuthStore((state) => state.user);
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [searchQuery, setSearchQuery] = useState('');
  const [currentPage, setCurrentPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [totalCount, setTotalCount] = useState(0);
  const PAGE_SIZE = 10;

  const [modalConfig, setModalConfig] = useState<ModalConfig>({
    isOpen: false,
    type: null,
    user: null
  });

  const fetchUsers = useCallback(async () => {
    setLoading(true);
    try {
      const params = { page: currentPage, page_size: PAGE_SIZE, search: searchQuery };
      const data = await adminService.getUsers(params);

      if (data.results) {
          setUsers(data.results);
          setTotalPages(Math.ceil(data.count / PAGE_SIZE));
          setTotalCount(data.count);
      } else if (Array.isArray(data)) {
          setUsers(data);
          setTotalCount(data.length);
      } else {
          setUsers([]);
          setTotalCount(0);
      }
    } catch (err) {
      console.error(err);
      toast.error("Error al cargar usuarios.");
    } finally {
      setLoading(false);
    }
  }, [currentPage, searchQuery]);

  useEffect(() => {
    fetchUsers();
  }, [fetchUsers]);

  const handleAction = async () => {
      const { type, user } = modalConfig;
      if (!user) return;

      try {
          if (type === 'delete') {
              await adminService.deleteUser(user.id);
              toast.success("Cuenta eliminada: sus datos personales se han borrado.");
          } else if (type === 'vip') {
              await adminService.updateUser(user.id, { is_vip: !user.is_vip });
              toast.success(`VIP ${user.is_vip ? 'quitado' : 'otorgado'}.`);
          } else if (type === 'staff') {
              await adminService.updateUser(user.id, { is_staff: !user.is_staff });
              toast.success("Permisos de Staff actualizados.");
          } else if (type === 'status') {
              await adminService.updateUser(user.id, { is_active: !user.is_active });
              toast.success(`Usuario ${user.is_active ? 'bloqueado' : 'activado'}.`);
          }
          fetchUsers();
      } catch (err) {
          toast.error(getErrorMessage(err));
      } finally {
          setModalConfig({ isOpen: false, type: null, user: null });
      }
  };

  const openModal = (type: ModalType, user: AdminUser) => {
      setModalConfig({ isOpen: true, type, user });
  };

  const headers = [
      { field: 'id', label: 'ID' },
      { field: 'username', label: 'Usuario' },
      { field: 'email', label: 'Email' },
      { field: 'role_display', label: 'Rol' },
      { field: 'is_active', label: 'Activo' },
      { field: 'date_joined', label: 'Registro' },
  ];

  const tableData = users.map(u => ({
      ...u,
      username: (
        <Link
            to={`/admin-panel/usuarios/${u.id}`}
            className="font-medium text-brand-ink hover:underline"
        >
            {u.username || u.email}
        </Link>
      ),
      role_display: (
        <span className="text-ink">
            {u.is_superuser ? 'Superusuario' : u.is_staff ? 'Staff' : 'Cliente'}
            {u.is_vip && <span className="ml-2 text-xs font-semibold text-warn">VIP</span>}
        </span>
      ),
      date_joined: <span className="tabular">{new Date(u.date_joined).toLocaleDateString()}</span>
  }));

  const renderActions = (user: AdminUser) => {
    const can = accountPermissions(me, user);
    const blocked = (allowed: boolean, label: string) => (allowed ? label : `${label}: ${can.reason ?? 'no permitido'}`);
    return (
      <>
          <RowAction label="Ver usuario" icon={Eye} to={`/admin-panel/usuarios/${user.id}`} />
          <RowAction
            label={blocked(can.canEdit, user.is_vip ? 'Quitar VIP' : 'Otorgar VIP')}
            icon={Crown}
            disabled={!can.canEdit}
            onClick={() => openModal('vip', user)}
          />
          {can.canToggleStaff && (
            <RowAction
              label={user.is_staff ? 'Quitar permisos de staff' : 'Otorgar permisos de staff'}
              icon={user.is_staff ? Shield : ShieldOff}
              onClick={() => openModal('staff', user)}
            />
          )}
          <RowAction
            label={blocked(can.canToggleActive, user.is_active ? 'Bloquear' : 'Activar')}
            icon={user.is_active ? UserCheck : UserX}
            disabled={!can.canToggleActive}
            onClick={() => openModal('status', user)}
          />
          <RowAction
            label={blocked(can.canDelete, 'Eliminar')}
            icon={Trash2}
            tone="danger"
            disabled={!can.canDelete}
            onClick={() => openModal('delete', user)}
          />
      </>
    );
  };

  const getModalMessage = () => {
    const { type, user } = modalConfig;
    if (!user) return "";
    const name = user.username || user.email;

    switch(type) {
        case 'delete': return `Se borrarán los datos personales de "${name}" y no podrá volver a entrar. Sus pedidos se conservan. No se puede deshacer.`;
        case 'vip': return `¿${user.is_vip ? 'Quitar' : 'Otorgar'} estatus VIP a "${name}"?`;
        case 'staff': return `¿${user.is_staff ? 'Quitar' : 'Otorgar'} permisos de Staff a "${name}"?`;
        case 'status': return `¿Deseas ${user.is_active ? 'bloquear' : 'activar'} el acceso a "${name}"?`;
        default: return "";
    }
  };

  return (
    <div className="w-full">
      <AdminPageHeader title="Usuarios" description="Control de accesos y perfiles de clientes" />

      <div className="mb-6 w-full max-w-lg">
          <label htmlFor="user-search" className="sr-only">Buscar usuarios</label>
          <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-faint" aria-hidden="true" />
              <input
                id="user-search"
                type="search"
                placeholder="Buscar por nombre, email, apodo..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className={`${fieldClass} h-10 pl-10`}
              />
          </div>
      </div>

      <AdminTable
          headers={headers}
          data={tableData}
          renderRowActions={(row) => {
            const user = users.find(u => u.id === row.id);
            return user ? renderActions(user) : null;
          }}
          isLoading={loading}
      />

      {!loading && totalCount > 0 && (
        <AdminPagination
            page={currentPage}
            totalPages={totalPages}
            onChange={setCurrentPage}
            summary={`Página ${currentPage} de ${totalPages} · ${totalCount} usuarios`}
        />
      )}

      <ConfirmModal
        isOpen={modalConfig.isOpen}
        onClose={() => setModalConfig({ ...modalConfig, isOpen: false })}
        onConfirm={handleAction}
        message={getModalMessage()}
        title={modalConfig.type === 'delete' ? "Eliminar cuenta" : "Cambiar el estado de la cuenta"}
        confirmLabel={modalConfig.type === 'delete' ? "Eliminar" : "Confirmar"}
        tone={modalConfig.type === 'delete' ? 'danger' : 'brand'}
      />
    </div>
  );
}
