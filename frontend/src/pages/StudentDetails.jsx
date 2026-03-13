import { useState, useEffect, useRef } from 'react';
import { useParams, useNavigate, useSearchParams } from 'react-router-dom';
import { ArrowLeft, AlertCircle, Wifi, WifiOff } from 'lucide-react';
import { api } from '../services/api';
import WebSocketService from '../services/socket';
import Button from '../components/ui/Button';
import Card from '../components/ui/Card';
import Sidebar from '../components/layout/Sidebar';
import Topbar from '../components/layout/Topbar';

import { useSession } from '../context/SessionContext';

export default function StudentDetails() {
  const { rollNo } = useParams();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const sessionId = searchParams.get('sessionId');

  const [student, setStudent] = useState(null);
  const [devices, setDevices] = useState({ usb: [], external: [] });
  const [network, setNetwork] = useState(null);
  const [processes, setProcesses] = useState([]);
  const [connectionStatus, setConnectionStatus] = useState('connecting');
  const [reconnectAttempt, setReconnectAttempt] = useState(0);
  const [loading, setLoading] = useState(true);
  const [highlightedPids, setHighlightedPids] = useState(new Set());

  const wsRef = useRef(null);
  const teacherName = localStorage.getItem('teacherName') || 'Professor';
  const { liveSession } = useSession();

  useEffect(() => {
    loadStudentData();
    return () => {
      if (wsRef.current) {
        wsRef.current.close();
      }
    };
  }, [rollNo]);

  useEffect(() => {
    if (sessionId) {
      connectWebSocket();
    }
  }, [sessionId, rollNo]);

  const loadStudentData = async () => {
    try {
      const [studentData, devicesData, networkData] = await Promise.all([
        api.students.getById(rollNo),
        api.students.getDevices(rollNo),
        api.students.getNetwork(rollNo),
      ]);

      setStudent(studentData);
      setDevices(devicesData);
      setNetwork(networkData);
    } catch (error) {
      console.error('Error loading student data:', error);
    } finally {
      setLoading(false);
    }
  };

  const connectWebSocket = () => {
    const token = localStorage.getItem('token');
    if (!token || !sessionId) return;

    const ws = new WebSocketService();
    wsRef.current = ws;

    ws.on('connected', () => {
      setConnectionStatus('connected');
      setReconnectAttempt(0);
    });

    ws.on('disconnected', () => {
      setConnectionStatus('disconnected');
    });

    ws.on('reconnecting', ({ attempt, delay }) => {
      setConnectionStatus('reconnecting');
      setReconnectAttempt(attempt);
    });

    ws.on('connectionLost', () => {
      setConnectionStatus('lost');
    });

    ws.on('process_snapshot', (data) => {
      setProcesses(data);
    });

    ws.on('process_new', (data) => {
      setProcesses((prev) => [...prev, data]);
      flashHighlight(data.pid);
    });

    ws.on('process_update', (data) => {
      setProcesses((prev) =>
        prev.map((p) => (p.pid === data.pid ? { ...p, ...data } : p))
      );
      const existingProcess = processes.find((p) => p.pid === data.pid);
      if (existingProcess) {
        const cpuIncrease = ((data.cpu - existingProcess.cpu) / existingProcess.cpu) * 100;
        if (cpuIncrease > 30) {
          flashHighlight(data.pid);
        }
      }
    });

    ws.on('process_end', (data) => {
      setProcesses((prev) =>
        prev.map((p) =>
          p.pid === data.pid ? { ...p, status: 'ended' } : p
        )
      );
      setTimeout(() => {
        setProcesses((prev) => prev.filter((p) => p.pid !== data.pid));
      }, 5000);
    });

    ws.connect(sessionId, rollNo, token).catch((error) => {
      console.error('WebSocket connection error:', error);
      setConnectionStatus('error');
    });
  };

  const flashHighlight = (pid) => {
    setHighlightedPids((prev) => new Set(prev).add(pid));
    setTimeout(() => {
      setHighlightedPids((prev) => {
        const next = new Set(prev);
        next.delete(pid);
        return next;
      });
    }, 1500);
  };

  const getConnectionStatusBadge = () => {
    switch (connectionStatus) {
      case 'connected':
        return (
          <div className="flex items-center space-x-2 text-[var(--color-success)]">
            <Wifi className="h-5 w-5" />
            <span className="font-medium">Connected</span>
          </div>
        );
      case 'connecting':
        return (
          <div className="flex items-center space-x-2 text-[var(--color-warning)]">
            <div className="animate-spin rounded-full h-4 w-4 border-b-2 border-[var(--color-warning)]"></div>
            <span className="font-medium">Connecting...</span>
          </div>
        );
      case 'reconnecting':
        return (
          <div className="flex items-center space-x-2 text-[var(--color-warning)]">
            <div className="animate-spin rounded-full h-4 w-4 border-b-2 border-[var(--color-warning)]"></div>
            <span className="font-medium">Reconnecting (Attempt {reconnectAttempt})</span>
          </div>
        );
      case 'lost':
      case 'disconnected':
      case 'error':
        return (
          <div className="flex items-center space-x-2 text-[var(--color-error)]">
            <WifiOff className="h-5 w-5" />
            <span className="font-medium">Connection Lost</span>
          </div>
        );
      default:
        return null;
    }
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-[var(--color-gray-50)] flex items-center justify-center">
        <div className="text-center">
          <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-[var(--color-primary)] mx-auto"></div>
          <p className="mt-4 text-[var(--color-gray-600)]">Loading student details...</p>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[var(--color-gray-50)]">
      <Sidebar />
      <div className="ml-64">
        <Topbar teacherName={teacherName} />
        <main className={`p-8 ${liveSession ? 'mt-28' : 'mt-16'}`}>
          <div className="max-w-7xl mx-auto">
            <div className="mb-6 flex items-center justify-between">
              <div className="flex items-center space-x-4">
                <Button
                  variant="ghost"
                  onClick={() => navigate(`/live-session/${sessionId}`)}
                >
                  <ArrowLeft className="h-5 w-5 mr-2" />
                  Back to Session
                </Button>
                <div>
                  <h1 className="text-3xl font-bold text-[var(--color-gray-900)]">
                    {rollNo}
                  </h1>
                  <p className="text-[var(--color-gray-600)]">{student?.name}</p>
                </div>
              </div>
              {getConnectionStatusBadge()}
            </div>

            <div className="grid grid-cols-12 gap-6">
              <div className="col-span-4 space-y-6">
                <Card className="p-6">
                  <h2 className="text-lg font-bold text-[var(--color-gray-900)] mb-4">
                    Connected Devices
                  </h2>
                  <div className="space-y-3">
                    {devices.usb?.length === 0 && devices.external?.length === 0 ? (
                      <p className="text-sm text-[var(--color-gray-500)]">No devices connected</p>
                    ) : (
                      <>
                        {devices.usb?.map((device, index) => (
                          <div key={index} className="flex items-center space-x-3 p-3 bg-[var(--color-gray-50)] rounded-lg">
                            <div className="w-2 h-2 rounded-full bg-[var(--color-success)]"></div>
                            <div>
                              <p className="font-medium text-sm">{device.name}</p>
                              <p className="text-xs text-[var(--color-gray-500)]">USB Device</p>
                            </div>
                          </div>
                        ))}
                        {devices.external?.map((device, index) => (
                          <div key={index} className="flex items-center space-x-3 p-3 bg-[var(--color-gray-50)] rounded-lg">
                            <div className="w-2 h-2 rounded-full bg-[var(--color-warning)]"></div>
                            <div>
                              <p className="font-medium text-sm">{device.name}</p>
                              <p className="text-xs text-[var(--color-gray-500)]">External Device</p>
                            </div>
                          </div>
                        ))}
                      </>
                    )}
                  </div>
                </Card>

                <Card className="p-6">
                  <h2 className="text-lg font-bold text-[var(--color-gray-900)] mb-4">
                    Network Information
                  </h2>
                  {network ? (
                    <div className="space-y-3 text-sm">
                      <div className="flex justify-between">
                        <span className="text-[var(--color-gray-600)]">IP Address:</span>
                        <span className="font-medium">{network.ip}</span>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-[var(--color-gray-600)]">Gateway:</span>
                        <span className="font-medium">{network.gateway}</span>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-[var(--color-gray-600)]">DNS:</span>
                        <span className="font-medium">{network.dns?.join(', ')}</span>
                      </div>
                      <div className="flex justify-between">
                        <span className="text-[var(--color-gray-600)]">Active Connections:</span>
                        <span className="font-medium">{network.activeConnections}</span>
                      </div>
                    </div>
                  ) : (
                    <p className="text-sm text-[var(--color-gray-500)]">No network data available</p>
                  )}
                </Card>
              </div>

              <div className="col-span-8">
                <Card className="overflow-hidden">
                  <div className="px-6 py-4 bg-[var(--color-gray-50)] border-b border-[var(--color-gray-200)]">
                    <h2 className="text-lg font-bold text-[var(--color-gray-900)]">
                      Live Processes ({processes.length})
                    </h2>
                  </div>
                  <div className="overflow-x-auto">
                    <table className="w-full">
                      <thead className="bg-[var(--color-gray-50)] border-b border-[var(--color-gray-200)]">
                        <tr>
                          <th className="px-6 py-3 text-left text-xs font-medium text-[var(--color-gray-700)] uppercase tracking-wider">
                            Process Name
                          </th>
                          <th className="px-6 py-3 text-left text-xs font-medium text-[var(--color-gray-700)] uppercase tracking-wider">
                            PID
                          </th>
                          <th className="px-6 py-3 text-left text-xs font-medium text-[var(--color-gray-700)] uppercase tracking-wider">
                            CPU %
                          </th>
                          <th className="px-6 py-3 text-left text-xs font-medium text-[var(--color-gray-700)] uppercase tracking-wider">
                            Memory (MB)
                          </th>
                          <th className="px-6 py-3 text-left text-xs font-medium text-[var(--color-gray-700)] uppercase tracking-wider">
                            Status
                          </th>
                        </tr>
                      </thead>
                      <tbody className="bg-white divide-y divide-[var(--color-gray-200)]">
                        {processes.length === 0 ? (
                          <tr>
                            <td colSpan="5" className="px-6 py-12 text-center text-[var(--color-gray-500)]">
                              {connectionStatus === 'connected' ? 'No processes running' : 'Waiting for connection...'}
                            </td>
                          </tr>
                        ) : (
                          processes.map((process) => (
                            <tr
                              key={process.pid}
                              className={`transition-all duration-300 ${
                                highlightedPids.has(process.pid)
                                  ? 'bg-[var(--color-warning)] bg-opacity-20'
                                  : process.status === 'ended'
                                  ? 'bg-[var(--color-gray-100)] text-[var(--color-gray-400)]'
                                  : 'hover:bg-[var(--color-gray-50)]'
                              }`}
                            >
                              <td className="px-6 py-4 whitespace-nowrap text-sm font-medium text-[var(--color-gray-900)]">
                                {process.name}
                              </td>
                              <td className="px-6 py-4 whitespace-nowrap text-sm text-[var(--color-gray-600)]">
                                {process.pid}
                              </td>
                              <td className="px-6 py-4 whitespace-nowrap text-sm text-[var(--color-gray-600)]">
                                {process.cpu?.toFixed(1)}%
                              </td>
                              <td className="px-6 py-4 whitespace-nowrap text-sm text-[var(--color-gray-600)]">
                                {process.memory?.toFixed(1)}
                              </td>
                              <td className="px-6 py-4 whitespace-nowrap text-sm">
                                <span
                                  className={`px-2 py-1 rounded-full text-xs ${
                                    process.status === 'running'
                                      ? 'bg-[var(--color-success)] bg-opacity-10 text-[var(--color-success)]'
                                      : 'bg-[var(--color-gray-200)] text-[var(--color-gray-600)]'
                                  }`}
                                >
                                  {process.status}
                                </span>
                              </td>
                            </tr>
                          ))
                        )}
                      </tbody>
                    </table>
                  </div>
                </Card>
              </div>
            </div>
          </div>
        </main>
      </div>
    </div>
  );
}
