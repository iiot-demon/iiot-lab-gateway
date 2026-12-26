"""PyModbus 3.11.2 sync TLS client with mandatory hostname/IP verification."""
import socket
from pymodbus.client import ModbusTcpClient, ModbusTlsClient
from transport_tls import client_context, required_path


class VerifiedModbusTlsClient(ModbusTlsClient):
    # The upstream 3.11.2 connect() omits server_hostname. Do not turn off
    # hostname verification to work around that. Supply the actual target instead.
    def connect(self):
        if self.socket:
            return True
        raw = None
        try:
            raw = socket.create_connection(
                (self.comm_params.host, self.comm_params.port),
                timeout=self.comm_params.timeout_connect,
                source_address=self.comm_params.source_address)
            self.socket = self.comm_params.sslctx.wrap_socket(
                raw, server_hostname=self.comm_params.host)
            return True
        except (OSError, ValueError):
            if raw is not None:
                raw.close()
            self.close()
            return False


def modbus_client(host, *, port=5020, timeout=1.5, retries=0):
    directory = required_path("MODBUS_TLS_DIR")
    if directory:
        return VerifiedModbusTlsClient(host, port=port, timeout=timeout, retries=retries,
                                       sslctx=client_context(directory))
    return ModbusTcpClient(host, port=port, timeout=timeout, retries=retries)
