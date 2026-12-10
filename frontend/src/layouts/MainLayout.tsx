import { useEffect, useState } from "react";
import { Button, Dropdown, Form, Input, Modal, message } from "antd";
import {
  FolderOutlined,
  SearchOutlined,
  ShareAltOutlined,
  DeleteOutlined,
  MoreOutlined,
  KeyOutlined,
  LogoutOutlined,
  UserOutlined,
} from "@ant-design/icons";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import type { MenuProps } from "antd";
import { apiChangePassword, apiLogout } from "../api/auth";
import { useAuthStore } from "../stores/auth";
import { alertAccess } from "../api/spaces";


interface PasswordForm {
  old_password: string;
  new_password: string;
  confirm: string;
}

/** 主布局：顶栏（品牌 + 导航 + 用户菜单）+ 内容区。 */
export default function MainLayout() {
  const navigate = useNavigate();
  const location = useLocation();
  const { user, refreshToken, setTokens, clear } = useAuthStore();
  const [pwdOpen, setPwdOpen] = useState(false);
  const [alertUserId, setAlertUserId] = useState<number | null>(null);
  useEffect(() => {
    let active = true;
    setAlertUserId(null);
    void alertAccess().then(({ allowed }) => {
      if (active && allowed) setAlertUserId(user?.id ?? null);
    }).catch(() => undefined);
    return () => { active = false; };
  }, [user?.id]);
  const [pwdLoading, setPwdLoading] = useState(false);
  const [form] = Form.useForm<PasswordForm>();

  const onLogout = async () => {
    try {
      await apiLogout(refreshToken);
    } catch {
      // 后端撤销失败也继续本地清理（token 已带上，尽力而为）
    }
    clear();
    message.success("已退出登录");
    navigate("/login", { replace: true });
  };

  const onChangePassword = async (values: PasswordForm) => {
    setPwdLoading(true);
    try {
      const pair = await apiChangePassword(values.old_password, values.new_password, refreshToken);
      setTokens(pair);
      message.success("密码已修改，其他设备会话已失效");
      setPwdOpen(false);
      form.resetFields();
    } catch {
      // 错误提示已由拦截器统一弹出
    } finally {
      setPwdLoading(false);
    }
  };

  const items: MenuProps["items"] = [
    { key: "username", label: <span style={{ fontWeight: 600 }}>{user?.username}</span>, disabled: true },
    { type: "divider" },
    { key: "system", label: "系统状态", onClick: () => navigate("/system") },
    ...(alertUserId === user?.id ? [{ key: "alerts", label: "系统告警", onClick: () => navigate("/alerts") }] : []),
    { key: "password", icon: <KeyOutlined />, label: "修改密码", onClick: () => setPwdOpen(true) },
    { key: "logout", icon: <LogoutOutlined />, label: "退出登录", onClick: () => void onLogout() },
  ];

  return (
    <div className="app-shell">
      <aside className="app-sidebar" aria-label="侧栏">
        <NavLink to="/" className="app-brand">云枢<span className="brand-dot" /></NavLink>
        <nav className="app-nav" aria-label="主导航">
          {[
            { to: "/", label: "文件", icon: <FolderOutlined /> },
            { to: "/search", label: "搜索", icon: <SearchOutlined /> },
            { to: "/shares", label: "分享", icon: <ShareAltOutlined /> },
            { to: "/trash", label: "回收站", icon: <DeleteOutlined /> },
          ].map((item) => (
            <NavLink aria-label={item.label} key={item.to} to={item.to} end={item.to === "/"}
              className={({ isActive }) => `nav-link${isActive || (item.to === "/" && location.pathname.startsWith("/folders/")) ? " is-active" : ""}`}>
              {item.icon}<span>{item.label}</span>
            </NavLink>
          ))}
        </nav>
        <Dropdown menu={{ items }} trigger={["click"]} placement="topLeft">
          <button className="account-button" aria-label="账号菜单">
            <UserOutlined /><span>{user?.username}</span><MoreOutlined />
          </button>
        </Dropdown>
      </aside>
      <main className="app-main" id="main-content"><Outlet /></main>
      <Modal
        title="修改密码"
        open={pwdOpen}
        onCancel={() => setPwdOpen(false)}
        footer={null}
        destroyOnClose
      >
        <Form form={form} layout="vertical" onFinish={onChangePassword}>
          <Form.Item
            name="old_password"
            label="原密码"
            rules={[{ required: true, message: "请输入原密码" }]}
          >
            <Input.Password />
          </Form.Item>
          <Form.Item
            name="new_password"
            label="新密码"
            rules={[
              { required: true, message: "请输入新密码" },
              { min: 8, message: "密码至少 8 位" },
            ]}
          >
            <Input.Password />
          </Form.Item>
          <Form.Item
            name="confirm"
            label="确认新密码"
            dependencies={["new_password"]}
            rules={[
              { required: true, message: "请再次输入新密码" },
              ({ getFieldValue }) => ({
                validator: (_, value) =>
                  !value || getFieldValue("new_password") === value
                    ? Promise.resolve()
                    : Promise.reject(new Error("两次输入的密码不一致")),
              }),
            ]}
          >
            <Input.Password />
          </Form.Item>
          <Button type="primary" htmlType="submit" block loading={pwdLoading}>
            确认修改
          </Button>
        </Form>
      </Modal>
    </div>
  );
}
