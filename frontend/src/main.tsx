import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { ConfigProvider } from 'antd'
import zhCN from 'antd/locale/zh_CN'
import './index.css'
import App from './App.tsx'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ConfigProvider
      locale={zhCN}
      theme={{
        token: {
          colorPrimary: '#1F4E79',
          colorInfo: '#1F4E79',
          colorLink: '#1F4E79',
          colorLinkHover: '#2A6396',
          colorText: '#1B1B19',
          colorTextSecondary: '#55524A',
          colorTextTertiary: '#6A6558',
          colorBorder: '#D7D2C4',
          colorBorderSecondary: '#E3DFD3',
          colorBgLayout: '#F5F3EC',
          colorBgContainer: '#FFFFFF',
          colorFillAlter: '#FBF9F3',
          colorFillSecondary: '#F0EDE4',
          borderRadius: 4,
          borderRadiusLG: 6,
          fontSize: 14,
          controlHeight: 32,
          fontFamily:
            "'Segoe UI', 'PingFang SC', 'Microsoft YaHei', system-ui, sans-serif",
        },
      }}
    >
      <App />
    </ConfigProvider>
  </StrictMode>,
)
