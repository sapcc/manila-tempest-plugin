# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#    http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

from tempest import config
from tempest.lib import decorators
from tempest.lib import exceptions
from testtools import testcase as tc

from manila_tempest_tests.tests.api import base

CONF = config.CONF


class SecurityServiceShareCreationBase(base.BaseSharesTest):
    """Use configured resources to exercise real backend provisioning."""

    @classmethod
    def skip_checks(cls):
        super(SecurityServiceShareCreationBase, cls).skip_checks()
        if not CONF.share.run_security_service_share_creation_tests:
            raise cls.skipException('Security service creation tests disabled')
        cls.network_id = getattr(
            CONF.share, '%s_share_creation_network_id' % cls.protocol)
        cls.required_types = getattr(
            CONF.share, '%s_share_creation_security_service_types' %
            cls.protocol)
        if cls.protocol not in CONF.share.enable_protocols:
            raise ValueError('Enable %s in share.enable_protocols' %
                             cls.protocol)
        if not CONF.share.multitenancy_enabled:
            raise ValueError('Share creation tests require multitenancy')
        if not (cls.network_id and
                CONF.share.security_service_share_creation_type_id and
                cls.required_types):
            raise ValueError('Configure share type, network and security '
                             'service types for %s creation' % cls.protocol)
        if cls.protocol == 'multi' and len(set(cls.required_types)) != 2:
            raise ValueError('MULTI requires two distinct security services')

    @classmethod
    def setup_clients(cls):
        cls.class_resources = []
        cls.method_resources = []
        cls.class_isolated_creds = []
        cls.method_isolated_creds = []
        super(SecurityServiceShareCreationBase, cls).setup_clients()

    @classmethod
    def provide_share_network(cls, shares_client, networks_client,
                              isolated_creds_client=None,
                              ignore_multitenancy_config=False):
        return cls.network_id

    @classmethod
    def clear_resources(cls, resources=None):
        if resources is None:
            resources = cls.method_resources
        owned_resources = []
        for resource in resources:
            if (resource['type'] == 'share_network' and
                    resource['id'] == cls.network_id):
                continue
            if resource['type'] != 'share':
                owned_resources.append(resource)
                continue
            if resource.get('deleted'):
                continue

            client = resource['client']
            try:
                current = client.get_share(resource['id'])
                if current['status'] != 'deleting':
                    client.delete_share(resource['id'])
                client.wait_for_resource_deletion(share_id=resource['id'])
            except exceptions.NotFound:
                pass
            resource['deleted'] = True
        super(SecurityServiceShareCreationBase, cls).clear_resources(
            owned_resources)

    def _test_create_get_delete_share(self):
        client = self.shares_v2_client
        services = client.list_security_services(
            detailed=True, params={'share_network_id': self.network_id})
        actual_types = set(service['type'] for service in services)
        self.assertTrue(
            set(self.required_types).issubset(actual_types),
            'Configured share network is missing required security services')

        share = self._create_share(
            share_protocol=self.protocol,
            share_network_id=self.network_id,
            share_type_id=CONF.share.security_service_share_creation_type_id,
            cleanup_in_class=False)
        client.wait_for_share_status(share['id'], 'available')
        current = client.get_share(share['id'])
        self.assertEqual('available', current['status'])
        self.assertEqual(self.protocol.upper(), current['share_proto'].upper())
        self.assertEqual(self.network_id, current['share_network_id'])

        exports = client.list_share_export_locations(share['id'], version='2.9')
        paths = [export['path'] for export in exports]
        self.assertTrue(paths, 'Share has no export locations')
        self.assertTrue(all(paths), 'Share has an empty export location')
        self.assertTrue(any(path.startswith('\\') for path in paths),
                        'Share has no SMB export location')
        if self.protocol == 'multi':
            self.assertTrue(any(':/' in path for path in paths),
                            'MULTI share has no NFS export location')

        client.delete_share(share['id'])
        client.wait_for_resource_deletion(share_id=share['id'])
        self.assertRaises(exceptions.NotFound, client.get_share, share['id'])


class CIFSSecurityServiceShareCreationTest(SecurityServiceShareCreationBase):
    protocol = 'cifs'
    protocols = ['cifs']

    @decorators.idempotent_id('c56c2640-cd37-48c7-af70-b7bc7bf052e4')
    @tc.attr(base.TAG_POSITIVE, base.TAG_BACKEND)
    def test_create_get_delete_share(self):
        self._test_create_get_delete_share()


class MultiSecurityServiceShareCreationTest(SecurityServiceShareCreationBase):
    protocol = 'multi'
    protocols = ['multi']

    @decorators.idempotent_id('15f07e65-68d2-4640-9cb9-2dc03cb94b97')
    @tc.attr(base.TAG_POSITIVE, base.TAG_BACKEND)
    def test_create_get_delete_share(self):
        self._test_create_get_delete_share()
