Name: anyconnector
Version: 0.1.0
Release: 1%{?dist}
Summary: Owner-operated MCP development server
License: MIT
Source0: AnyConnector
%global debug_package %{nil}
%global __strip /bin/true
%description
AnyConnector provides an owner-configured MCP development interface.
%install
mkdir -p %{buildroot}/usr/local/bin
install -m 755 %{SOURCE0} %{buildroot}/usr/local/bin/AnyConnector
%files
/usr/local/bin/AnyConnector
